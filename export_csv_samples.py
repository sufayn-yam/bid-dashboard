
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "migration_inputs" / "csv_samples"

COMPANIES = {
    "yam": ROOT / "data",
    "amafhh": ROOT / "data" / "amafhh",
}

FILES = [
    "sam_bids.csv",
    "sam_records.csv",
    "bid_results.csv",
    "usa_awards.csv",
    "usa_coverage.csv",
    "usa_winner_stats.csv",
    "award_evidence.csv",
    "award_checks.csv",
    "winner_stats.csv",
    "status_by_agent.csv",
    "unknowns_review.csv",
    "unknowns_review_RESOLVED.csv",
    "our_awards.csv",
]

SAMPLE_SIZE = 100

for company, source in COMPANIES.items():
    destination = OUTPUT / company
    destination.mkdir(parents=True, exist_ok=True)

    print(f"\nProcessing {company.upper()}")

    for filename in FILES:
        path = source / filename

        if not path.exists():
            print(f"[SKIPPED] {filename} - Not found")
            continue

        try:
            df = pd.read_csv(
                path,
                dtype=str,
                low_memory=False
            )

            if len(df) <= SAMPLE_SIZE:
                sample = df.copy()
            else:
                status_col = next(
                    (
                        c for c in df.columns
                        if c.lower().strip() in [
                            "status",
                            "bid_status",
                            "award_status",
                            "result",
                            "outcome",
                        ]
                    ),
                    None
                )

                if status_col:
                    groups = list(
                        df.groupby(status_col, dropna=False)
                    )

                    per_group = max(
                        1, SAMPLE_SIZE // len(groups)
                    )

                    sample = pd.concat([
                        group.sample(
                            n=min(len(group), per_group),
                            random_state=42
                        )
                        for _, group in groups
                    ]).head(SAMPLE_SIZE)

                    remaining = SAMPLE_SIZE - len(sample)

                    if remaining > 0:
                        unused = df.drop(index=sample.index)

                        sample = pd.concat([
                            sample,
                            unused.sample(
                                n=min(remaining, len(unused)),
                                random_state=42
                            )
                        ])
                else:
                    sample = df.sample(
                        n=SAMPLE_SIZE,
                        random_state=42
                    )

            output_file = destination / filename
            sample.to_csv(output_file, index=False)

            print(
                f"[SUCCESS] {filename}: "
                f"{len(sample):,} / {len(df):,} rows"
            )

        except Exception as e:
            print(f"[ERROR] {filename}: {e}")

print("\nCSV sample export completed.")
print(f"Output: {OUTPUT}")
