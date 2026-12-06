"""Readable synthetic papers with deliberately separate validation/test results."""
from pathlib import Path
import pymupdf
root=Path(__file__).resolve().parents[1]/'backend/data/accuracy-demo-fixtures'
root.mkdir(parents=True,exist_ok=True)
for i in range(1,4):
    document=pymupdf.open()
    for text in [f'Synthetic research fixture {i}.\nObjective: investigate grouping.\nMethod: K-means.\nDataset: Atlas v{i}, 120 samples.\nPopulation: generated points.\nPreprocessing: standard scaling.',
        f'Evaluation split: 80 training / 40 held-out samples.\nValidation silhouette was {0.70+i/100:.2f}.\nTest silhouette was {0.60+i/100:.2f} on 40 held-out samples.\nLimitation: synthetic data and a single seed.\nFigure 1 is unavailable in extracted text.']:
        document.new_page().insert_text((60,60),text)
    document.save(root/f'paper-{i}.pdf');document.close()
(root/'sparse.csv').write_text('a,b\n0,10\n1,11\n2,\n3,\n4,\n5,\n6,\n7,\n8,\n9,\n')
print('Created labeled synthetic accuracy fixtures under backend/data/accuracy-demo-fixtures.')
