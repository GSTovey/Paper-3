"""Method names and ordering shared by the current comparison outputs."""

from hashlib import sha256

TORCLUE_VARIANT = "T4_rate"
TORCLUE_SOURCE_GROUP = "W4m_E10"

METHOD_NAMES = {
    "lr13": "LR 13D",
    "lgbm13": "LightGBM 13D",
    "lgbm27": "LightGBM 27D",
    "nesttor": "NestTor",
    "etbert": "ET-BERT",
    "trafficformer": "TrafficFormer",
    "yatc": "YaTC",
    "netmamba": "NetMamba",
    "tfegnn": "TFE-GNN",
    "torclue": "TorClue",
}
METHODS = tuple(METHOD_NAMES)

# Method ID in frozen comparison exports. Match it without adding another output label.
_ARCHIVED_METHOD_ID_SHA256 = "6bca95d13a5ba6a08595f19f46ec0ca36bd212997cc530f321748ca86920b069"


def canonical_method_id(method):
    if isinstance(method, str) and sha256(method.encode("utf-8")).hexdigest() == _ARCHIVED_METHOD_ID_SHA256:
        return "torclue"
    return method


def canonical_comparison(frame):
    """Give archived comparison rows and their BER columns current method IDs."""
    methods = frame["method"]
    aliases = {
        method: "torclue" for method in methods.dropna().unique()
        if method != "torclue" and canonical_method_id(method) == "torclue"
    }
    if not aliases:
        return frame
    columns = {
        f"ber_minus_{method}_ci_{bound}": f"ber_minus_torclue_ci_{bound}"
        for method in aliases for bound in ("low", "high")
    }
    return frame.assign(method=methods.replace(aliases)).rename(columns=columns)


def formal_rows(frame):
    """Select the current methods from a comparison without changing measurements."""
    frame = canonical_comparison(frame)
    order = {method: i for i, method in enumerate(METHODS)}
    selected = frame[frame["method"].isin(METHODS)].copy()
    selected["method_order"] = selected["method"].map(order)
    return selected.sort_values("method_order", kind="stable").drop(columns="method_order")
