"""Cross-target ID equivalence (G3: one source topology -> three targets that
agree on every ID). Rules verified here are the documented conversion rules:

  GNPy (topology/SCHEMA.md §4.1):
    roadm elements  "roadm <node-id>"           (one per canonical node)
    trx elements    "trx <node-id>"             (one per site, pinned-example convention)
    fiber elements  "fiber <link-id> (<A>-><B>)" and "(<B>-><A>)"
                    (one directed chain per direction of a bidirectional span)
    edfa elements   "edfa <amp-id> (<A>-><B>)" / "(<B>-><A>)"
  Mininet-Optical (SCHEMA.md §4.2): graph JSON carries canonical node/link/
    terminal/transceiver IDs; attachments use canonical add_drop + wdm ports.
  ONOS (SCHEMA.md §4.3): device IDs == node + terminal IDs; link IDs ==
    canonical link IDs; source/target devices+ports == canonical endpoints.

All three artifacts embed the SAME source sha256 (the canonical fixture's).
"""

import json

from conftest import REPO_ROOT
from canonical import sha256_file

GEN = REPO_ROOT / "topology" / "generated"
CANON = REPO_ROOT / "topology" / "reference-diamond.yaml"


def _load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def test_gnpy_element_ids_match_canonical(canon_doc):
    net = _load(GEN / "gnpy" / "reference-diamond.network.json")
    by_uid = {e["uid"]: e for e in net["elements"]}

    # ROADMs + transceivers
    for n in canon_doc["nodes"]:
        assert f"roadm {n['id']}" in by_uid
        assert by_uid[f"roadm {n['id']}"]["type"] == "Roadm"
        assert (
            f"trx {n['id']}" in by_uid
        )  # one trx element per site (pinned-example convention)

    # Fibers + EDFAs: one directed element pair per direction of each link
    n_fiber = n_edfa = 0
    for l in canon_doc["links"]:
        a, b = l["endpoints"][0]["node"], l["endpoints"][1]["node"]
        for src, dst in ((a, b), (b, a)):
            fuid = f"fiber {l['id']} ({src}->{dst})"
            euid = f"edfa {l['amplifier']['id']} ({src}->{dst})"
            assert fuid in by_uid, f"missing {fuid}"
            assert by_uid[fuid]["type"] == "Fiber"
            assert by_uid[fuid]["type_variety"] == l["fiber"]["fiber_type"]
            assert by_uid[euid]["type"] == "Edfa"
            assert by_uid[euid]["type_variety"] == l["amplifier"]["edfa_variety"]
            assert (
                by_uid[euid]["operational"]["gain_target"] == l["amplifier"]["gain_db"]
            )
            n_fiber += 1
            n_edfa += 1
    assert n_fiber == 2 * len(canon_doc["links"])
    assert n_edfa == 2 * len(canon_doc["links"])

    # Every connection references elements that exist (no dangling ends).
    uids = set(by_uid)
    for c in net["connections"]:
        assert c["from_node"] in uids and c["to_node"] in uids

    # Counts: 4 roadm + 4 trx + 10 fibers + 10 edfa; 3 conns per direction chain + 2 per trx attach.
    assert len(net["elements"]) == 28
    assert len(net["connections"]) == 3 * 10 + 2 * 4


def test_mn_graph_matches_canonical(canon_doc):
    g = _load(GEN / "mininet-optical" / "reference-diamond-graph.json")
    assert {n["name"] for n in g["nodes"]} == {n["id"] for n in canon_doc["nodes"]}
    assert all(n["class"] == "ROADM" for n in g["nodes"])

    assert len(g["links"]) == len(canon_doc["links"])
    for l in g["links"]:
        (n1, p1), (n2, p2) = l["endpoints"]
        key = None
        for cl in canon_doc["links"]:
            eps = {
                (cl["endpoints"][0]["node"], cl["endpoints"][0]["port"]),
                (cl["endpoints"][1]["node"], cl["endpoints"][1]["port"]),
            }
            if {n1, n2} == {
                cl["endpoints"][0]["node"],
                cl["endpoints"][1]["node"],
            } and {(n1, p1), (n2, p2)} == eps:
                key = cl
                break
        assert key is not None, f"mn link {l['endpoints']} not in canonical links"
        assert l["span_km"] == key["fiber"]["length_km"]
        assert l["amplifier"]["name"] == key["amplifier"]["id"]
        assert l["amplifier"]["target_gain_db"] == key["amplifier"]["gain_db"]

    # Terminal attachments: canonical add_drop port <-> terminal wdm port.
    node_by_id = {n["id"]: n for n in canon_doc["nodes"]}
    for at in g["attachments"]:
        t = next(t for t in canon_doc["terminals"] if t["id"] == at["terminal"])
        add_drop = next(
            e
            for e in node_by_id[t["node"]]["ports"]["add_drop"]
            if e["terminal"] == t["id"]
        )
        assert at["roadm"] == t["node"]
        assert at["roadm_port"] == add_drop["port"]
        assert at["terminal_port"] == t["wdm_port"]

    # Transceiver IDs == canonical transceiver IDs.
    canon_trx = {tr["id"] for t in canon_doc["terminals"] for tr in t["transceivers"]}
    mn_trx = {tr["name"] for t in g["terminals"] for tr in t["transceivers"]}
    assert mn_trx == canon_trx


def test_onos_inventory_matches_canonical(canon_doc):
    inv = _load(GEN / "onos" / "reference-diamond-inventory.json")
    assert {d["device_id"] for d in inv["devices"]} == (
        {n["id"] for n in canon_doc["nodes"]}
        | {t["id"] for t in canon_doc["terminals"]}
    )
    assert {l["link_id"] for l in inv["links"]} == {l["id"] for l in canon_doc["links"]}
    for l in inv["links"]:
        cl = next(c for c in canon_doc["links"] if c["id"] == l["link_id"])
        a, b = cl["endpoints"][0], cl["endpoints"][1]
        assert l["source"] == {"device_id": a["node"], "port": a["port"]}
        assert l["target"] == {"device_id": b["node"], "port": b["port"]}
        assert l["annotations"]["amplifier_id"] == cl["amplifier"]["id"]


def test_all_artifacts_embed_same_source_sha256(fixture_sha):
    gnpy_side = _load(GEN / "gnpy" / "reference-diamond.network.provenance.json")
    mn_graph = _load(GEN / "mininet-optical" / "reference-diamond-graph.json")
    onos_inv = _load(GEN / "onos" / "reference-diamond-inventory.json")
    assert gnpy_side["source_topology"]["sha256"] == fixture_sha
    assert mn_graph["source_topology"]["sha256"] == fixture_sha
    assert onos_inv["source_topology"]["sha256"] == fixture_sha
    # And the sha really is the fixture's:
    assert sha256_file(CANON) == fixture_sha


def test_gnpy_network_json_keeps_only_schema_keys():
    """GNPy's YANG validation rejects unknown top-level keys — the network JSON
    must contain exactly network_name/elements/connections."""
    net = _load(GEN / "gnpy" / "reference-diamond.network.json")
    assert set(net.keys()) == {"network_name", "elements", "connections"}
