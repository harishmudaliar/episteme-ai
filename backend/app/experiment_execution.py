"""Registered CPU experiment templates and bounded execution helpers."""
import csv
import hashlib
import html
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer
from sklearn.metrics import calinski_harabasz_score, davies_bouldin_score, silhouette_score
from sklearn.preprocessing import MinMaxScaler, StandardScaler
from threadpoolctl import threadpool_limits


TEMPLATES = {('clustering', 1): 'kmeans'}
MAX_CSV_BYTES = 8 * 1024 * 1024
MAX_ROWS = 5000
MAX_FEATURES = 50
MAX_PLOT_POINTS = 1000


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def timestamp() -> str:
    return utc_now().isoformat()


def _read_csv(path: Path, expected_fingerprint: str, features: list[str]) -> np.ndarray:
    if not path.is_file():
        raise ValueError('The approved CSV dataset file is unavailable to the experiment worker.')
    if path.stat().st_size > MAX_CSV_BYTES:
        raise ValueError('The approved CSV exceeds the 8 MB experiment input limit.')
    fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    if fingerprint != expected_fingerprint:
        raise ValueError('The approved CSV fingerprint no longer matches the saved dataset version.')
    rows: list[list[float]] = []
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        if not headers:
            raise ValueError('The approved CSV has no header row.')
        missing_columns = [name for name in features if name not in headers]
        if missing_columns:
            raise ValueError(f'Approved feature columns are missing from the CSV: {", ".join(missing_columns)}.')
        for row_number, row in enumerate(reader, start=2):
            if len(rows) >= MAX_ROWS:
                break
            values = []
            for name in features:
                raw = (row.get(name) or '').strip()
                if raw.lower() in {'', 'na', 'n/a', 'nan', 'null', 'none'}:
                    values.append(float('nan'))
                    continue
                try:
                    values.append(float(raw))
                except ValueError as exc:
                    raise ValueError(f'Feature "{name}" contains a non-numeric value at CSV row {row_number}.') from exc
            rows.append(values)
    if not rows:
        raise ValueError('The approved CSV contains no data rows.')
    matrix = np.asarray(rows, dtype=np.float64)
    if np.isinf(matrix).any():
        raise ValueError('Selected CSV features contain infinite values; replace them with finite numbers.')
    return matrix


def _demo_matrix() -> np.ndarray:
    rng = np.random.RandomState(2026)
    centers = np.asarray([[-2.8, -1.6], [2.4, -1.2], [0.1, 2.8]], dtype=np.float64)
    chunks = [rng.normal(center, 0.48, size=(40, 2)) for center in centers]
    return np.vstack(chunks)


def _preprocess(matrix: np.ndarray, configuration: dict[str, Any]) -> tuple[np.ndarray, int, list[str]]:
    logs: list[str] = []
    missing = np.isnan(matrix)
    if missing.any():
        if configuration['missing_value_strategy'] == 'drop_rows':
            keep = ~missing.any(axis=1)
            removed = int((~keep).sum())
            matrix = matrix[keep]
            logs.append(f'Dropped {removed} rows with missing selected feature values.')
        else:
            empty_columns = np.isnan(matrix).all(axis=0)
            if empty_columns.any():
                names = [configuration['feature_columns'][index] for index, is_empty in enumerate(empty_columns) if is_empty]
                raise ValueError(f'Mean imputation cannot fill entirely empty feature columns: {", ".join(names)}.')
            matrix = SimpleImputer(strategy='mean').fit_transform(matrix)
            logs.append('Imputed missing selected feature values with per-column means.')
    if matrix.shape[0] < configuration['cluster_count']:
        raise ValueError(
            f'Only {matrix.shape[0]} usable rows remain, fewer than the requested '
            f'{configuration["cluster_count"]} clusters. Choose another missing-value strategy or dataset.'
        )
    if not np.isfinite(matrix).all():
        raise ValueError('Selected features contain invalid values after missing-value preprocessing.')
    preprocessing = configuration['preprocessing']
    if preprocessing == 'standardize':
        matrix = StandardScaler().fit_transform(matrix)
        logs.append('Standardized selected features to zero mean and unit variance.')
    elif preprocessing == 'minmax':
        matrix = MinMaxScaler().fit_transform(matrix)
        logs.append('Scaled selected features to the [0, 1] range.')
    else:
        logs.append('Used selected feature values without scaling.')
    return matrix, int(matrix.shape[0]), logs


def _metric_results(matrix: np.ndarray, labels: np.ndarray, requested: list[str], seed: int) -> dict[str, dict[str, Any]]:
    observed = int(np.unique(labels).size)
    rows = int(matrix.shape[0])
    results: dict[str, dict[str, Any]] = {}
    for metric in requested:
        if metric == 'silhouette':
            if observed < 2:
                results[metric] = {'value': None, 'available': False, 'reason': 'Silhouette requires at least 2 observed clusters; K-means formed 1.'}
            elif observed >= rows:
                results[metric] = {'value': None, 'available': False, 'reason': 'Silhouette requires fewer observed clusters than usable rows.'}
            else:
                sample_size = min(rows, 1000)
                if sample_size < rows:
                    rng = np.random.RandomState(seed)
                    chosen = rng.choice(rows, sample_size, replace=False)
                    sample_labels = labels[chosen]
                    sample_matrix = matrix[chosen]
                else:
                    sample_labels = labels
                    sample_matrix = matrix
                sample_clusters = int(np.unique(sample_labels).size)
                if sample_clusters < 2 or sample_clusters >= sample_size:
                    results[metric] = {
                        'value': None,
                        'available': False,
                        'reason': f'Silhouette requires 2..{sample_size - 1} observed clusters in its deterministic sample; found {sample_clusters}.',
                    }
                else:
                    results[metric] = {
                        'value': float(silhouette_score(sample_matrix, sample_labels)),
                        'available': True,
                        'sample_size': sample_size,
                        'reason': None,
                    }
        elif observed < 2:
            results[metric] = {'value': None, 'available': False, 'reason': f'{metric} requires at least 2 observed clusters; K-means formed 1.'}
        elif observed >= rows:
            results[metric] = {'value': None, 'available': False, 'reason': f'{metric} requires fewer observed clusters than usable rows.'}
        elif metric == 'calinski_harabasz':
            results[metric] = {'value': float(calinski_harabasz_score(matrix, labels)), 'available': True, 'reason': None}
        elif metric == 'davies_bouldin':
            results[metric] = {'value': float(davies_bouldin_score(matrix, labels)), 'available': True, 'reason': None}
        else:
            raise ValueError(f'The registered clustering template does not support metric "{metric}".')
    return results


def _visualization_coordinates(matrix: np.ndarray, feature_columns: list[str]) -> tuple[np.ndarray, str, str, str]:
    if matrix.shape[1] > 2:
        coordinates = PCA(n_components=2, svd_solver='full').fit_transform(matrix)
        return coordinates, 'PC 1', 'PC 2', 'Principal component analysis (PCA) to 2D for visualization only; clustering used all selected features.'
    if matrix.shape[1] == 2:
        return matrix, feature_columns[0], feature_columns[1], 'Plot uses the two selected features; no dimensionality reduction.'
    count = matrix.shape[0]
    jitter = np.linspace(-0.035, 0.035, count, dtype=np.float64)
    return np.column_stack((matrix[:, 0], jitter)), feature_columns[0], 'Visibility jitter', 'Single selected feature; vertical jitter is only for visibility (no dimensionality reduction).'


def _make_svg(matrix: np.ndarray, labels: np.ndarray, feature_columns: list[str], seed: int) -> tuple[str, str]:
    coordinates, x_label, y_label, description = _visualization_coordinates(matrix, feature_columns)
    rows = coordinates.shape[0]
    if rows > MAX_PLOT_POINTS:
        rng = np.random.RandomState(seed)
        selected = np.sort(rng.choice(rows, MAX_PLOT_POINTS, replace=False))
        coordinates = coordinates[selected]
        labels = labels[selected]
        description += f' Displaying a deterministic sample of {MAX_PLOT_POINTS} of {rows} rows.'
    width, height = 720, 470
    left, top, plot_width, plot_height = 72.0, 38.0, 610.0, 360.0
    mins = coordinates.min(axis=0)
    spans = np.maximum(coordinates.max(axis=0) - mins, 1e-9)
    colors = ['#4338ca', '#0d9488', '#d97706', '#be123c', '#2563eb', '#7c3aed', '#059669', '#ea580c']
    points = []
    for point, label in zip(coordinates, labels):
        x = left + 10 + (float(point[0] - mins[0]) / float(spans[0])) * (plot_width - 20)
        y = top + plot_height - 10 - (float(point[1] - mins[1]) / float(spans[1])) * (plot_height - 20)
        points.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{colors[int(label) % len(colors)]}" fill-opacity="0.78"/>')
    feature_text = html.escape(', '.join(feature_columns), quote=True)
    x_axis_text = html.escape(x_label, quote=True)
    y_axis_text = html.escape(y_label, quote=True)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">'
        f'<title>K-means clusters</title><desc>{html.escape(description)}</desc>'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<rect x="{left}" y="{top}" width="{plot_width}" height="{plot_height}" fill="#f8fafc" stroke="#cbd5e1"/>'
        + ''.join(points)
        + f'<text x="{width / 2}" y="445" text-anchor="middle" font-family="sans-serif" font-size="12">{x_axis_text}{": " + feature_text if len(feature_columns) > 2 else ""}</text>'
        + f'<text x="18" y="{top + plot_height / 2}" transform="rotate(-90 18 {top + plot_height / 2})" text-anchor="middle" font-family="sans-serif" font-size="12">{y_axis_text}</text>'
        + '</svg>'
    )
    return svg, description


def execute_clustering(configuration: dict[str, Any], dataset_snapshot: dict[str, Any], dataset_path: str | None) -> dict[str, Any]:
    """Run the registered clustering template; the caller enforces the process timeout."""
    started = utc_now()
    logs = [f'{timestamp()} Started clustering template v1.']
    features = configuration.get('feature_columns') or []
    if not features or len(features) > MAX_FEATURES:
        raise ValueError(f'Choose between 1 and {MAX_FEATURES} numeric feature columns.')
    if dataset_snapshot.get('mode') == 'demo':
        if dataset_snapshot.get('id') != 'demo:clustering-v1':
            raise ValueError('The approved demo dataset version is not registered.')
        demo_features = {'feature_1': 0, 'feature_2': 1}
        if any(feature not in demo_features for feature in features):
            raise ValueError('The approved demo features must be feature_1 and/or feature_2.')
        matrix = _demo_matrix()[:, [demo_features[feature] for feature in features]]
        if len(features) > 2:
            raise ValueError('The demo dataset only contains feature_1 and feature_2.')
        logs.append('Loaded the registered synthetic demo dataset (120 rows).')
    elif dataset_snapshot.get('mode') == 'csv_version':
        if not dataset_path:
            raise ValueError('The approved CSV dataset version is unavailable to the worker.')
        matrix = _read_csv(Path(dataset_path), str(dataset_snapshot.get('fingerprint') or ''), features)
        logs.append(f'Loaded CSV version {dataset_snapshot.get("version")} after verifying its SHA-256 fingerprint.')
    else:
        raise ValueError('The approved dataset mode is not supported by this worker.')
    if matrix.shape[1] != len(features):
        raise ValueError('The approved feature columns do not match the dataset input.')
    matrix, used_rows, preprocessing_logs = _preprocess(matrix, configuration)
    logs.extend(preprocessing_logs)
    parameters = {
        'n_clusters': int(configuration['cluster_count']),
        'random_state': int(configuration['random_seed']),
        'n_init': 10,
        'max_iter': 300,
        'tol': 1e-4,
        'algorithm': 'lloyd',
    }
    if parameters['n_clusters'] > used_rows:
        raise ValueError(f'The requested {parameters["n_clusters"]} clusters exceed the {used_rows} usable rows.')
    logs.append(f'Fitting K-means with {parameters["n_clusters"]} clusters, seed {parameters["random_state"]}, and bounded parameters.')
    with threadpool_limits(limits=1):
        model = KMeans(**parameters)
        labels = model.fit_predict(matrix)
        metric_results = _metric_results(matrix, labels, list(configuration['evaluation_metrics']), parameters['random_state'])
    observed = int(np.unique(labels).size)
    logs.append(f'K-means completed: {used_rows} usable rows, {observed} observed clusters.')
    for name, result in metric_results.items():
        if result['available']:
            logs.append(f'{name}={result["value"]:.6f}.')
        else:
            logs.append(f'{name} unavailable: {result["reason"]}')
    svg, visualization_description = _make_svg(matrix, labels, features, parameters['random_state'])
    finished = utc_now()
    dependencies = {
        'python': platform.python_version(),
        'numpy': np.__version__,
        'scikit_learn': version('scikit-learn'),
    }
    logs.append(f'Finished clustering run at {finished.isoformat()}.')
    return {
        'template': {'id': 'clustering', 'version': 1},
        'configuration': configuration,
        'dataset': {
            'id': dataset_snapshot.get('id'),
            'mode': dataset_snapshot.get('mode'),
            'source_id': dataset_snapshot.get('source_id'),
            'dataset_version_id': dataset_snapshot.get('dataset_version_id'),
            'title': dataset_snapshot.get('title'),
            'version': dataset_snapshot.get('version'),
            'fingerprint': dataset_snapshot.get('fingerprint'),
            'row_count': dataset_snapshot.get('row_count'),
            'usable_row_count': used_rows,
        },
        'feature_columns': features,
        'preprocessing': configuration['preprocessing'],
        'parameters': parameters,
        'seed': parameters['random_state'],
        'observed_cluster_count': observed,
        'inertia': float(model.inertia_),
        'metrics': metric_results,
        'dependency_versions': dependencies,
        'started_at': started.isoformat(),
        'finished_at': finished.isoformat(),
        'duration_seconds': round((finished - started).total_seconds(), 4),
        'visualization': {
            'file_name': 'cluster-plot.svg',
            'description': visualization_description,
            'dimensionality_reduction': 'PCA' if matrix.shape[1] > 2 else None,
        },
        'logs': logs,
        'plot_svg': svg,
    }


def _compute_child(connection, configuration: dict[str, Any], dataset_snapshot: dict[str, Any], dataset_path: str | None):
    try:
        connection.send({'result': execute_clustering(configuration, dataset_snapshot, dataset_path)})
    except Exception as exc:
        connection.send({'error': str(exc)[:2000]})
    finally:
        connection.close()


def run_bounded_process(target, arguments: tuple[Any, ...], timeout_seconds: int) -> Any:
    """Run importable work in a killable subprocess with a strict wall-clock limit."""
    if timeout_seconds < 1:
        raise ValueError('Experiment runtime limit must be at least one second.')
    if '<locals>' in target.__qualname__:
        raise ValueError('Experiment worker target must be importable from a module.')
    backend_root = Path(__file__).resolve().parents[1]
    helper = Path(__file__).with_name('experiment_execution_child.py')
    # Process IPC files are short lived and must be writable by the worker
    # subprocess even when artifact storage is mounted read-only. Keep this
    # scratch location independently configurable.
    scratch_root = Path(os.getenv(
        'EXPERIMENT_PROCESS_DIR', str(backend_root / 'data' / 'experiments' / '.process')
    )).resolve()
    scratch_root.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex
    request_path = scratch_root / f'{run_id}-request.json'
    result_path = scratch_root / f'{run_id}-result.json'
    process = None
    try:
        request_path.write_text(json.dumps({
            'module': target.__module__,
            'qualname': target.__qualname__,
            'arguments': arguments,
        }, allow_nan=False), encoding='utf-8')
        environment = os.environ.copy()
        import_path = os.pathsep.join(dict.fromkeys([str(backend_root), *sys.path]))
        existing_path = environment.get('PYTHONPATH', '')
        environment['PYTHONPATH'] = os.pathsep.join(filter(None, [import_path, existing_path]))
        process = subprocess.Popen(
            [sys.executable, str(helper), str(request_path), str(result_path)],
            cwd=str(backend_root),
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **({'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}),
        )
        try:
            exit_code = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            raise TimeoutError(f'Experiment exceeded the {timeout_seconds}-second runtime limit and was terminated.')
        if not result_path.is_file():
            raise RuntimeError(f'Experiment worker process exited without a result (exit code {exit_code}).')
        message = json.loads(result_path.read_text(encoding='utf-8'))
        if 'error' in message:
            raise ValueError(message['error'])
        return message['result']
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        request_path.unlink(missing_ok=True)
        result_path.unlink(missing_ok=True)


def execute_clustering_bounded(configuration: dict[str, Any], dataset_snapshot: dict[str, Any], dataset_path: str | None, timeout_seconds: int) -> dict[str, Any]:
    """Run model code in a killable child process with a strict wall-clock limit."""
    return run_bounded_process(
        _compute_child,
        (configuration, dataset_snapshot, dataset_path),
        timeout_seconds,
    )
