"""Method names and ordering shared by the current comparison outputs."""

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
    "torfacet": "TorFacet",
}
METHODS = tuple(METHOD_NAMES)


def formal_rows(frame):
    """Select the current methods from a comparison without changing measurements."""
    order = {method: i for i, method in enumerate(METHODS)}
    selected = frame[frame["method"].isin(METHODS)].copy()
    selected["method_order"] = selected["method"].map(order)
    return selected.sort_values("method_order", kind="stable").drop(columns="method_order")
