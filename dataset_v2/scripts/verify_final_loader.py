"""One final release integration read; no fitting or test measurements."""
from pathlib import Path
from datetime import datetime, timezone
import json
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
from dataset_v2.loader import load_objects, load_features, iter_measurements

pointer = json.loads((ROOT / 'CURRENT_RELEASE.json').read_text(encoding='utf8'))
release = ROOT / pointer['release_path']
snapshot = ROOT / pointer['feature_snapshot']
card = json.loads((release / 'DATASET_CARD.json').read_text(encoding='utf8'))
summary = json.loads((snapshot / 'SNAPSHOT_SUMMARY.json').read_text(encoding='utf8'))
objects = load_objects(split='train', require_timeseries=True, min_points=20, band='r')
features = load_features(view='observed_flux', split='train', min_points=20, band='r')
assert len(objects) > 0
assert list(features.index) == objects.object_id.tolist()
assert features.notna().all().all()
assert set(features.columns) == {'p1_observed', 'p2_observed'}
labels = objects.set_index('object_id').loc[features.index, 'label']
assert labels.index.equals(features.index)
chunk = next(iter_measurements(objects.object_id.iloc[:3], band='r', valid_only=True))
assert len(chunk) > 0
assert chunk.object_id.isin(objects.object_id.iloc[:3]).all()
assert chunk.band.eq('r').all() and chunk.use_flux_native.all()
assert {'time_value', 'time_kind', 'mag', 'magerr', 'catflags', 'source_segment'} <= set(chunk)
try:
    load_objects(split='test_new_sky')
except PermissionError:
    sealed = True
else:
    raise AssertionError('Test view must be explicitly requested')
segments = pd.read_csv(snapshot / 'features_by_segment.csv', dtype={'object_id':str,'ztf_oid':str}, low_memory=False)
assert segments.groupby('ztf_oid').object_id.nunique().max() == 1
assert card['valid_timeseries_objects'] == summary['objects_with_valid_measurements']
assert card['actual_rows'] == summary['canonical_rows']
assert card['actual_valid_measurements'] == summary['canonical_valid_rows']
result = {
    'utc': datetime.now(timezone.utc).isoformat(),
    'release': pointer['release_path'], 'status': 'PASS',
    'train_objects_r_ge20': len(objects), 'train_class_counts': labels.value_counts().to_dict(),
    'numeric_feature_shape': list(features.shape), 'all_observed_features_nonnull': True,
    'labels_and_features_index_aligned': True, 'actual_measurement_rows_read':len(chunk),
    'default_test_sealed':sealed, 'unique_oid_owner':True,
    'card_matches_materialized_snapshot':True, 'training_performed':False,
    'scope':'Real loader integration read of train objects only; frozen split invariants separately in RELEASE_CHECKS.json.'
}
(release / 'LOADER_READ_CHECK.json').write_text(json.dumps(result, indent=2, ensure_ascii=False),encoding='utf8')
print(json.dumps(result,ensure_ascii=False))
