"""Tests for ontology export to Turtle and JSON-LD formats."""

from __future__ import annotations

import json

import pytest

from app.services.export_service import _export_rdf, _export_json
from app.services.graph_service import GraphData


# ---------------------------------------------------------------------------
# Turtle export
# ---------------------------------------------------------------------------
def test_export_turtle(sample_graph_data: GraphData):
    """Exporting graph data as Turtle produces valid RDF containing expected URIs."""
    ttl_output = _export_rdf(
        sample_graph_data,
        fmt="ttl",
        namespace_uri="http://example.org/test#",
    )

    assert isinstance(ttl_output, str)
    assert len(ttl_output) > 0

    # The output should contain the class URIs and labels
    assert "Building" in ttl_output
    assert "Floor" in ttl_output

    # Turtle files contain triple-terminating periods
    assert "." in ttl_output


def test_export_turtle_empty_graph():
    """Exporting an empty graph produces a valid (possibly minimal) Turtle document."""
    empty_graph = GraphData(nodes=[], edges=[])
    ttl_output = _export_rdf(
        empty_graph,
        fmt="ttl",
        namespace_uri="http://example.org/empty#",
    )

    assert isinstance(ttl_output, str)


# ---------------------------------------------------------------------------
# JSON-LD export
# ---------------------------------------------------------------------------
def test_export_jsonld(sample_graph_data: GraphData):
    """Exporting graph data as JSON-LD produces valid JSON with RDF content."""
    jsonld_output = _export_rdf(
        sample_graph_data,
        fmt="jsonld",
        namespace_uri="http://example.org/test#",
    )

    assert isinstance(jsonld_output, str)

    # Must be valid JSON
    data = json.loads(jsonld_output)
    assert isinstance(data, (dict, list))

    # Verify our entities appear somewhere in the serialized output
    raw = json.dumps(data) if isinstance(data, dict) else json.dumps(data)
    assert "Building" in raw
    assert "Floor" in raw


def test_export_jsonld_empty_graph():
    """Exporting an empty graph produces valid JSON."""
    empty_graph = GraphData(nodes=[], edges=[])
    jsonld_output = _export_rdf(
        empty_graph,
        fmt="jsonld",
        namespace_uri="http://example.org/empty#",
    )

    assert isinstance(jsonld_output, str)
    data = json.loads(jsonld_output)
    assert isinstance(data, (dict, list))


# ---------------------------------------------------------------------------
# JSON export
# ---------------------------------------------------------------------------
def test_export_json(sample_graph_data: GraphData):
    """Exporting graph data as JSON produces valid JSON with nodes and edges."""
    json_output = _export_json(sample_graph_data)

    assert isinstance(json_output, str)

    data = json.loads(json_output)
    assert "nodes" in data
    assert "edges" in data
    assert len(data["nodes"]) == 2
    assert len(data["edges"]) == 1
    assert data["nodes"][0]["label"] == "Building"


def test_export_unsupported_format(sample_graph_data: GraphData):
    """Requesting an unsupported RDF format raises ValueError."""
    with pytest.raises(ValueError, match="Unsupported export format"):
        _export_rdf(
            sample_graph_data,
            fmt="unsupported",
            namespace_uri="http://example.org/test#",
        )


# ---------------------------------------------------------------------------
# OWL semantics of exported properties
# ---------------------------------------------------------------------------
from rdflib import Graph, URIRef  # noqa: E402
from rdflib.collection import Collection  # noqa: E402
from rdflib.namespace import OWL, RDF, RDFS, XSD  # noqa: E402

from app.services.graph_service import GraphEdge, GraphNode  # noqa: E402

NS = "http://example.org/plant#"


def _parse(graph_data: GraphData) -> Graph:
    ttl = _export_rdf(graph_data, fmt="ttl", namespace_uri=NS)
    return Graph().parse(data=ttl, format="turtle")


def _classes(*names: str) -> list[GraphNode]:
    return [GraphNode(uri=NS + n, label=n, node_type="class") for n in names]


def _union_members(g: Graph, node) -> set[URIRef]:
    return set(Collection(g, g.value(node, OWL.unionOf)))


def test_unnamed_relations_do_not_intersect_domains():
    """Several unnamed RELATED_TO edges share one property, with a union domain."""
    data = GraphData(
        nodes=_classes("Pump", "Motor", "Valve"),
        edges=[
            GraphEdge(source_uri=NS + "Valve", target_uri=NS + "Pump", edge_type="RELATED_TO"),
            GraphEdge(source_uri=NS + "Motor", target_uri=NS + "Pump", edge_type="RELATED_TO"),
        ],
    )
    g = _parse(data)
    prop = URIRef(NS + "relatedTo")

    domains = list(g.objects(prop, RDFS.domain))
    assert len(domains) == 1, "several rdfs:domain triples would mean an intersection"
    assert _union_members(g, domains[0]) == {URIRef(NS + "Valve"), URIRef(NS + "Motor")}
    assert list(g.objects(prop, RDFS.range)) == [URIRef(NS + "Pump")]


def test_named_relation_keeps_plain_domain_and_range():
    data = GraphData(
        nodes=_classes("Pump", "Motor"),
        edges=[GraphEdge(source_uri=NS + "Pump", target_uri=NS + "Motor",
                         edge_type="RELATED_TO", label="drivenBy")],
    )
    g = _parse(data)
    prop = URIRef(NS + "drivenBy")
    assert (prop, RDF.type, OWL.ObjectProperty) in g
    assert (prop, RDFS.domain, URIRef(NS + "Pump")) in g
    assert (prop, RDFS.range, URIRef(NS + "Motor")) in g


def test_has_property_becomes_domain_not_haskey():
    data = GraphData(
        nodes=_classes("Pump", "Motor")
        + [GraphNode(uri=NS + "serialNumber", label="serial number", node_type="property")],
        edges=[
            GraphEdge(source_uri=NS + "Pump", target_uri=NS + "serialNumber",
                      edge_type="HAS_PROPERTY"),
            GraphEdge(source_uri=NS + "Motor", target_uri=NS + "serialNumber",
                      edge_type="HAS_PROPERTY"),
        ],
    )
    g = _parse(data)
    assert not list(g.triples((None, OWL.hasKey, None)))
    prop = URIRef(NS + "serialNumber")
    domain = g.value(prop, RDFS.domain)
    assert _union_members(g, domain) == {URIRef(NS + "Pump"), URIRef(NS + "Motor")}


def test_has_property_between_classes_is_an_object_property():
    data = GraphData(
        nodes=_classes("Pump", "Impeller"),
        edges=[GraphEdge(source_uri=NS + "Pump", target_uri=NS + "Impeller",
                         edge_type="HAS_PROPERTY", label="hasImpeller")],
    )
    g = _parse(data)
    prop = URIRef(NS + "hasImpeller")
    assert not list(g.triples((None, OWL.hasKey, None)))
    assert (prop, RDF.type, OWL.ObjectProperty) in g
    assert (prop, RDFS.domain, URIRef(NS + "Pump")) in g
    assert (prop, RDFS.range, URIRef(NS + "Impeller")) in g


def test_datatype_range_makes_a_datatype_property():
    """A property stored with range_datatype exports as owl:DatatypeProperty with that range."""
    data = GraphData(
        nodes=_classes("Pump")
        + [GraphNode(uri=NS + "flowRate", label="flow rate", node_type="property",
                     properties={"range_datatype": "xsd:float"})],
        edges=[GraphEdge(source_uri=NS + "flowRate", target_uri=NS + "Pump", edge_type="DOMAIN")],
    )
    g = _parse(data)
    prop = URIRef(NS + "flowRate")
    assert (prop, RDF.type, OWL.DatatypeProperty) in g
    assert (prop, RDF.type, OWL.ObjectProperty) not in g
    assert (prop, RDFS.range, XSD.float) in g
    assert (prop, RDFS.domain, URIRef(NS + "Pump")) in g


def test_property_without_datatype_stays_object_property():
    data = GraphData(
        nodes=_classes("Pump", "Site")
        + [GraphNode(uri=NS + "locatedAt", label="located at", node_type="property")],
        edges=[
            GraphEdge(source_uri=NS + "locatedAt", target_uri=NS + "Pump", edge_type="DOMAIN"),
            GraphEdge(source_uri=NS + "locatedAt", target_uri=NS + "Site", edge_type="RANGE"),
        ],
    )
    g = _parse(data)
    prop = URIRef(NS + "locatedAt")
    assert (prop, RDF.type, OWL.ObjectProperty) in g
    assert (prop, RDFS.range, URIRef(NS + "Site")) in g


def test_rdfxml_export_of_unions_parses():
    data = GraphData(
        nodes=_classes("Pump", "Motor", "Valve"),
        edges=[
            GraphEdge(source_uri=NS + "Valve", target_uri=NS + "Pump", edge_type="RELATED_TO"),
            GraphEdge(source_uri=NS + "Motor", target_uri=NS + "Pump", edge_type="RELATED_TO"),
        ],
    )
    Graph().parse(data=_export_rdf(data, fmt="owl", namespace_uri=NS), format="xml")
