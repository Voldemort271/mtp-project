"""Tests for static propagation/observability flow features."""

import pandas as pd
import pytest

from features.flow import (
    FLOW_FEATURE_COLUMNS,
    attach_flow_features,
    flow_features,
)
from ml_pmt import OutcomeChangeModel


SOURCE = """
def f(x):
    y = x + 1
    if y > 2:
        z = helper(y)
        return z
    raise ValueError(y)

def g(a):
    total = 0
    for item in a:
        total += item
    assert total > 0
    return total
"""


def test_flow_features_mark_control_and_observation_context():
    features = flow_features(SOURCE)

    # line 4: `if y > 2` condition
    assert features[4]["flow_in_condition"] == 1
    assert features[4]["flow_control_depth"] == 1
    # line 5: call inside branch, feeds return
    assert features[5]["flow_in_branch"] == 1
    assert features[5]["flow_has_call"] == 1
    assert features[5]["flow_feeds_return"] == 1
    # line 6: return with call
    assert features[6]["flow_is_return"] == 1
    # line 7: raise statement
    assert features[7]["flow_is_raise"] == 1
    # line 11: loop
    assert features[11]["flow_in_loop"] == 1
    # line 13: assert condition
    assert features[13]["flow_is_assert"] == 1
    assert features[13]["flow_feeds_assert"] == 1
    # all function-body lines share scope stats
    assert features[3]["flow_module_level"] == 0
    assert features[3]["flow_function_returns"] == 1


def test_flow_features_handle_syntax_errors_and_module_level():
    assert flow_features("def broken(:\n") == {}
    features = flow_features("X = 1\nprint(X)\n")
    assert features[1]["flow_module_level"] == 1
    assert features[1]["flow_used_later"] == 1
    assert features[2]["flow_has_call"] == 1


def test_attach_flow_features_joins_by_version_file_and_line():
    pairs = pd.DataFrame(
        {
            "source_version": ["v1", "v1", "v2"],
            "file": ["a.py", "a.py", "a.py"],
            "line_number": [4, 999, 4],
            "value": [1, 2, 3],
        }
    )
    resolver = lambda version, file: SOURCE if version == "v1" else None  # noqa: E731

    out = attach_flow_features(pairs, resolver)

    assert all(column in out.columns for column in FLOW_FEATURE_COLUMNS)
    # v1 line 4 is the `if y > 2` condition line
    assert out.loc[0, "flow_in_condition"] == 1
    # unknown line defaults to zeros
    assert out.loc[1, "flow_in_condition"] == 0
    # unresolved source defaults to zeros
    assert out.loc[2, "flow_in_condition"] == 0
    assert len(out) == len(pairs)


def test_extra_numeric_features_extend_model_schema():
    training = pd.DataFrame(
        [
            {
                "mutation_type": "MOR",
                "mutated_operator": "+",
                "replacement_operator": "-",
                "ast_depth": 3,
                "parent_node_type": "If",
                "test_covers_mutation": 1,
                "baseline_test_result": "fail",
                "outcome_changed": label,
                "flow_in_condition": 1,
            }
            for label in (0, 1)
        ]
    )
    model = OutcomeChangeModel(
        n_estimators=10, random_state=7, extra_numeric_features=("flow_in_condition",)
    ).fit(training)
    inference = training.drop(columns=["outcome_changed"])
    probabilities = model.predict_probabilities(inference)

    assert probabilities.shape == (2,)
    with pytest.raises(ValueError, match="flow_in_condition"):
        model.predict_probabilities(inference.drop(columns=["flow_in_condition"]))
