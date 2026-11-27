"""Collect 1688 detail URLs using the local worker; checkpoint each result."""
import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path


def read_checkpoint(path):
    """Return each URL's latest recorded status; reject damaged checkpoints."""
    latest = {}
    if path.exists():
        with path.open(encoding='utf-8') as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    latest[row['url']] = row
                except (ValueError, KeyError) as exc:
                    raise ValueError(f'Invalid checkpoint line {line_number}: {exc}') from exc
    return latest


def plan_urls(urls, latest, retry_errors=False):
    """Keep source order, deduplicate URLs, and retry errors only when requested."""
    result, seen = [], set()
    for index, url in enumerate(urls, 1):
        url = url.strip()
        if not url or url in seen:
            continue
        seen.add(url)
        previous = latest.get(url)
        if previous and ('product' in previous or not retry_errors):
            continue
        result.append((index, url))
    return result


async def collect(plan, output):
    """Collect sequentially, storing raw and parsed data before the next URL."""
    from ecommerce_crawler_worker.services.crawler.platforms.shop1688.crawler import Shop1688Crawler
    from ecommerce_crawler_worker.services.crawler.platforms.shop1688.parser import parse_data_to_item

    crawler = Shop1688Crawler()
    output.parent.mkdir(parents=True, exist_ok=True)
    for index, url in plan:
        record = {'index': index, 'url': url, 'collected_at': datetime.now(timezone.utc).isoformat()}
        try:
            ok, raw = await crawler._fetch_product_data(url)
            if not ok:
                raise RuntimeError(str(raw))
            product = parse_data_to_item(raw)
            product.original_url = url
            record.update(product=product.to_dict(), raw=raw)
        except Exception as exc:
            record['error'] = str(exc)
        with output.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        print(f"{index} {'OK' if 'product' in record else 'FAILED'}", flush=True)


def main():
    """Read UTF-8 URLs and run or preview the resumable collection plan."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--urls', required=True, type=Path, help='UTF-8 text file, one URL per line')
    parser.add_argument('--output', required=True, type=Path, help='JSONL checkpoint path')
    parser.add_argument('--retry-errors', action='store_true', help='retry URLs whose latest record is an error')
    parser.add_argument('--dry-run', action='store_true', help='show pending count without network access')
    args = parser.parse_args()
    plan = plan_urls(args.urls.read_text(encoding='utf-8-sig').splitlines(), read_checkpoint(args.output), args.retry_errors)
    print(f'Pending URLs: {len(plan)}', flush=True)
    if not args.dry_run:
        asyncio.run(collect(plan, args.output))


if __name__ == '__main__':
    main()
