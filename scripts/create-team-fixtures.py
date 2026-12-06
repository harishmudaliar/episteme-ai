"""Create clearly synthetic, two-page papers and a sparse CPU demo dataset."""
from pathlib import Path
import pymupdf

folder = Path(__file__).resolve().parents[1] / 'backend/data/team-demo-fixtures'
folder.mkdir(parents=True, exist_ok=True)
for i in range(3):
    document = pymupdf.open()
    for text in [f'Synthetic paper {i+1}. Method: K-means on a synthetic dataset of 120 samples.',
                 f'Evaluation: all rows, no test split. Metric: silhouette. Result: {0.7+i/100}. Limitation: synthetic data.']:
        document.new_page().insert_text((72, 72), text)
    document.save(folder / f'paper-{i+1}.pdf')
    document.close()
(folder / 'sparse.csv').write_text('a,b\n0,10\n1,11\n2,\n3,\n4,\n5,\n6,\n7,\n8,\n9,\n')
print('Created 3 synthetic paper PDFs and sparse.csv under backend/data/team-demo-fixtures.')
