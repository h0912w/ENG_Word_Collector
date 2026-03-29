"""Export all collected words to a single text file for downstream processing."""
from pathlib import Path
import pyarrow.parquet as pq

def export_all_words(output_path: str = "output/ALL_WORDS.txt"):
    """Export all token_canonical values from all Parquet shards to a single text file."""
    warehouse_path = Path("data/warehouse")
    output_file = Path(output_path)
    output_file.parent.mkdir(parents=True, exist_ok=True)

    all_words = set()

    # Read all Parquet shard files
    for shard_file in warehouse_path.rglob("*.parquet"):
        table = pq.read_table(shard_file)
        # Get token_canonical column
        if "token_canonical" in table.column_names:
            words = table.column("token_canonical").to_pylist()
            all_words.update(words)

    # Sort and write
    sorted_words = sorted(all_words)
    with open(output_file, "w", encoding="utf-8") as f:
        for word in sorted_words:
            f.write(word + "\n")

    print(f"Exported {len(sorted_words):,} unique words to {output_file}")
    return output_file

if __name__ == "__main__":
    export_all_words()
