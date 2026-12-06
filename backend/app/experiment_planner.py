"""Editable default proposal for the first registered experiment template."""
from typing import Any

from .schemas import ClusteringConfiguration


TEMPLATE_ID = 'clustering'
TEMPLATE_VERSION = 1
DEMO_DATASET_ID = 'demo:clustering-v1'
DEMO_DATASET = {
    'id': DEMO_DATASET_ID,
    'mode': 'demo',
    'title': 'Synthetic clustering demo dataset',
    'version': 1,
    'fingerprint': 'fixture-clustering-v1',
    'row_count': 120,
    'columns': [
        {'name': 'feature_1', 'type': 'number'},
        {'name': 'feature_2', 'type': 'number'},
    ],
}
DEFAULT_METRICS = ['silhouette', 'calinski_harabasz', 'davies_bouldin']


def propose_clustering(
    question: str,
    dataset: dict[str, Any],
) -> tuple[ClusteringConfiguration, str]:
    """Create reviewable defaults; this planner does not authorize or queue a run."""
    numeric_columns = [
        column['name']
        for column in dataset['columns']
        if column.get('type') in {'integer', 'number'}
    ]
    if not numeric_columns:
        raise ValueError('The selected dataset version has no numeric feature columns for K-means.')
    if dataset['row_count'] < 3:
        raise ValueError('The selected dataset version needs at least 3 rows for the default clustering proposal.')
    configuration = ClusteringConfiguration(
        dataset_mode=dataset['mode'],
        dataset_version_id=dataset.get('dataset_version_id'),
        feature_columns=numeric_columns,
        preprocessing='standardize',
        missing_value_strategy='mean_impute',
        method='kmeans',
        cluster_count=3,
        random_seed=17,
        evaluation_metrics=DEFAULT_METRICS,
    )
    title = dataset['title']
    summary = (
        f'Proposed K-means with {len(numeric_columns)} numeric feature column(s) from {title}. '
        f'The configuration is editable and requires researcher approval before it is queued.'
    )
    if question:
        summary = f'{summary} Research question: {question[:300]}'
    return configuration, summary
