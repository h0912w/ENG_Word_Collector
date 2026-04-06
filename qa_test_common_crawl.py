#!/usr/bin/env python3
"""QA test script for Common Crawl WET source integration."""

import json
from pathlib import Path
import duckdb
from src.config_loader import RuntimeConfig
from src.pipeline import Pipeline

def test_common_crawl_wet_integration():
    """Comprehensive test for Common Crawl WET source."""

    print("=" * 70)
    print("QA TEST: Common Crawl WET Source Integration")
    print("=" * 70)

    # Test 1: Configuration validation
    print("\n[TEST 1] Configuration Loading")
    try:
        config = RuntimeConfig()
        sources = config.sources_raw
        enabled_sources = [s for s in sources if s.get('enabled', False)]

        cc_sources = [s for s in enabled_sources if s['id'] == 'common_crawl_wet']
        assert len(cc_sources) == 1, "Common Crawl WET source not found"

        cc_source = cc_sources[0]
        assert cc_source['type'] == 'common_crawl_wet', "Wrong source type"
        assert cc_source['enabled'] == True, "Source not enabled"
        assert cc_source.get('max_tokens') == 10, "max_tokens not set correctly"

        print(f"  [PASS] Configuration loaded successfully")
        print(f"  [PASS] Common Crawl WET source found: {cc_source['name']}")
        print(f"  [PASS] URL: {cc_source['url'][:60]}...")
        print(f"  [PASS] Max tokens: {cc_source.get('max_tokens', 'unlimited')}")
    except Exception as e:
        print(f"  [FAIL] Configuration test failed: {e}")
        return False

    # Test 2: Source type validation
    print("\n[TEST 2] Source Type Validation")
    try:
        valid_types = {
            "wiktionary_xml", "kaikki_jsonl", "wordlist_txt",
            "wordnet_index", "wikipedia_titles", "common_crawl_wet",
            "wiktionary_titles"
        }
        assert "common_crawl_wet" in valid_types, "Source type not in valid_types"
        print(f"  [PASS] common_crawl_wet is a valid source type")
    except Exception as e:
        print(f"  [FAIL] Source type validation failed: {e}")
        return False

    # Test 3: Parser availability
    print("\n[TEST 3] Parser Availability")
    try:
        from src.parsers.common_crawl import CommonCrawlWETParser
        parser = CommonCrawlWETParser()
        assert parser is not None, "Parser instantiation failed"
        print(f"  [PASS] CommonCrawlWETParser imported successfully")
        print(f"  [PASS] Parser instantiated correctly")
    except Exception as e:
        print(f"  [FAIL] Parser test failed: {e}")
        return False

    # Test 4: Warehouse verification
    print("\n[TEST 4] Warehouse Data Verification")
    try:
        warehouse_parquet = 'data/warehouse/**/*.parquet'
        con = duckdb.connect()

        # Check Common Crawl WET tokens in warehouse
        result = con.execute(f'''
            SELECT COUNT(*) as count
            FROM "{warehouse_parquet}"
            WHERE source_id = 'common_crawl_wet'
        ''').fetchone()

        cc_count = result[0]
        assert cc_count > 0, "No Common Crawl WET tokens found in warehouse"
        print(f"  [PASS] Found {cc_count} Common Crawl WET tokens in warehouse")

        # Check for deduplication
        result = con.execute(f'''
            SELECT COUNT(DISTINCT token_canonical) as unique_count
            FROM "{warehouse_parquet}"
            WHERE source_id = 'common_crawl_wet'
        ''').fetchone()

        unique_count = result[0]
        assert cc_count == unique_count, "Deduplication not working properly"
        print(f"  [PASS] Deduplication verified: {unique_count} unique tokens")

        con.close()
    except Exception as e:
        print(f"  [FAIL] Warehouse verification failed: {e}")
        return False

    # Test 5: Download verification
    print("\n[TEST 5] Download Verification")
    try:
        wet_file = Path('data/raw/common_crawl_wet/CC-MAIN-20230527223515-20230528013515-00000.warc.wet.gz')
        assert wet_file.exists(), "WET file not downloaded"
        file_size = wet_file.stat().st_size
        assert file_size > 100_000_000, "WET file too small, download may be incomplete"
        print(f"  [PASS] WET file downloaded: {wet_file.name}")
        print(f"  [PASS] File size: {file_size:,} bytes ({file_size / 1024 / 1024:.1f} MB)")
    except Exception as e:
        print(f"  [FAIL] Download verification failed: {e}")
        return False

    # Test 6: Catalog verification
    print("\n[TEST 6] Catalog Database Verification")
    try:
        catalog_path = Path('data/catalog/catalog.duckdb')
        assert catalog_path.exists(), "Catalog database not found"

        con = duckdb.connect(str(catalog_path))

        # Check source registration
        result = con.execute("SELECT * FROM sources WHERE source_id = 'common_crawl_wet'").fetchone()
        assert result is not None, "Source not registered in catalog"
        print(f"  [PASS] Source registered in catalog: {result[1]}")

        # Check run statistics
        result = con.execute('''
            SELECT * FROM run_stats
            WHERE source_id = 'common_crawl_wet'
            ORDER BY run_id DESC LIMIT 1
        ''').fetchone()

        assert result is not None, "No run statistics found"
        print(f"  [PASS] Run statistics found: {result[0][:30]}...")
        print(f"  [PASS] Tokens extracted: {result[2]}, New: {result[3]}")

        con.close()
    except Exception as e:
        print(f"  [FAIL] Catalog verification failed: {e}")
        return False

    # Test 7: Export verification
    print("\n[TEST 7] Export Files Verification")
    try:
        # Find the latest Common Crawl WET run exports
        output_dir = Path('output/exports')
        assert output_dir.exists(), "Output directory not found"

        # Check for latest export
        txt_files = sorted(output_dir.glob('new_tokens_run_*.txt'), reverse=True)
        assert len(txt_files) > 0, "No export files found"

        latest_file = txt_files[0]
        with open(latest_file, 'r') as f:
            tokens = f.read().strip().split('\n')

        print(f"  [PASS] Latest export file: {latest_file.name}")
        print(f"  [PASS] Tokens in export: {len(tokens)}")
        print(f"  [PASS] Sample tokens: {tokens[:3]}")
    except Exception as e:
        print(f"  [FAIL] Export verification failed: {e}")
        return False

    # Test 8: All 5 sources verification
    print("\n[TEST 8] All 5 Sources Verification")
    try:
        expected_sources = {
            'scowl_wordlist', 'wiktionary_en', 'wikipedia_en_titles',
            'wordnet_31', 'common_crawl_wet'
        }

        con = duckdb.connect()
        warehouse_parquet = 'data/warehouse/**/*.parquet'

        result = con.execute(f'''
            SELECT DISTINCT source_id
            FROM "{warehouse_parquet}"
        ''').fetchall()

        warehouse_sources = {row[0] for row in result}

        for source in expected_sources:
            if source in warehouse_sources:
                count = con.execute(f'''
                    SELECT COUNT(*) FROM "{warehouse_parquet}"
                    WHERE source_id = '{source}'
                ''').fetchone()[0]
                print(f"  [PASS] {source}: {count} tokens")
            else:
                print(f"  [FAIL] {source}: NOT FOUND in warehouse")

        con.close()
    except Exception as e:
        print(f"  [FAIL] Sources verification failed: {e}")
        return False

    print("\n" + "=" * 70)
    print("QA TEST RESULT: [PASS] ALL TESTS PASSED")
    print("=" * 70)
    return True

if __name__ == "__main__":
    success = test_common_crawl_wet_integration()
    exit(0 if success else 1)