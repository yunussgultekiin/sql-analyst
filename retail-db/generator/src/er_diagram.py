import math
import re
from collections import defaultdict
from dataclasses import dataclass
from html import escape
from pathlib import Path
import graphviz
from .database import Database

COLUMNS_QUERY = """
SELECT c.relname AS table_name,
       a.attname AS column_name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       EXISTS (SELECT 1 FROM pg_constraint AS k WHERE k.conrelid = c.oid AND k.contype = 'p' AND a.attnum = ANY (k.conkey)) AS is_primary_key,
       EXISTS (SELECT 1 FROM pg_constraint AS k WHERE k.conrelid = c.oid AND k.contype = 'f' AND a.attnum = ANY (k.conkey)) AS is_foreign_key
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
JOIN pg_attribute AS a ON a.attrelid = c.oid
WHERE n.nspname = %s AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY c.relname, a.attnum
"""

FOREIGN_KEYS_QUERY = """
SELECT k.conname AS constraint_name,
       child.relname AS child_table,
       parent.relname AS parent_table,
       EXISTS (SELECT 1 FROM pg_attribute AS a WHERE a.attrelid = k.conrelid AND a.attnum = ANY (k.conkey) AND NOT a.attnotnull) AS is_optional,
       EXISTS (SELECT 1 FROM pg_constraint AS u WHERE u.conrelid = k.conrelid AND u.contype IN ('p', 'u') AND u.conkey <@ k.conkey) AS is_one_to_one
FROM pg_constraint AS k
JOIN pg_class AS child ON child.oid = k.conrelid
JOIN pg_class AS parent ON parent.oid = k.confrelid
JOIN pg_namespace AS n ON n.oid = child.relnamespace
WHERE n.nspname = %s AND k.contype = 'f'
ORDER BY child.relname, k.conname
"""

HEADER_COLOR = "#1F3A5F"
BORDER_COLOR = "#334155"
TYPE_COLOR = "#64748B"
KEY_COLOR = "#B45309"
FONT = "DejaVu Sans"
PNG_DPI = "150"
ISOLATED_TABLES_PER_ROW = 3
EXACTLY_ONE = "teetee"
ZERO_OR_ONE = "teeodot"
ZERO_OR_MANY = "crowodot"
ARROW_TIP_PREFIXES = ("s,", "e,")
EDGE_POSITION = re.compile(r'pos="(?P<value>[se],[^"]*)"')

@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    is_primary_key: bool
    is_foreign_key: bool

    @property
    def key_marker(self) -> str:
        return ", ".join(marker for marker, flag in (("PK", self.is_primary_key), ("FK", self.is_foreign_key)) if flag)

@dataclass(frozen=True)
class ForeignKey:
    child_table: str
    parent_table: str
    is_optional: bool
    is_one_to_one: bool

    @property
    def parent_symbol(self) -> str:
        return ZERO_OR_ONE if self.is_optional else EXACTLY_ONE

    @property
    def child_symbol(self) -> str:
        return ZERO_OR_ONE if self.is_one_to_one else ZERO_OR_MANY

class SchemaIntrospector:
    def __init__(self, database: Database) -> None:
        self._database = database

    def tables(self, schema: str) -> dict[str, list[ColumnInfo]]:
        tables: defaultdict[str, list[ColumnInfo]] = defaultdict(list)
        for row in self._database.fetch_all(COLUMNS_QUERY, (schema,)):
            data_type = row["data_type"].removesuffix(" without time zone")
            tables[row["table_name"]].append(ColumnInfo(row["column_name"], data_type, row["is_primary_key"], row["is_foreign_key"]))
        return dict(tables)

    def foreign_keys(self, schema: str) -> list[ForeignKey]:
        rows = self._database.fetch_all(FOREIGN_KEYS_QUERY, (schema,))
        return [ForeignKey(row["child_table"], row["parent_table"], row["is_optional"], row["is_one_to_one"]) for row in rows]

class ErDiagramRenderer:
    def __init__(self, introspector: SchemaIntrospector, output_directory: Path) -> None:
        self._introspector = introspector
        self._output_directory = output_directory

    def render(self, schema: str, file_stem: str) -> None:
        tables = self._introspector.tables(schema)
        foreign_keys = self._introspector.foreign_keys(schema)
        graph = self._graph(schema, tables, foreign_keys)
        self._output_directory.mkdir(parents=True, exist_ok=True)
        (self._output_directory / f"{file_stem}.svg").write_bytes(self._pipe(graph, "svg", foreign_keys))
        graph.graph_attr["dpi"] = PNG_DPI
        (self._output_directory / f"{file_stem}.png").write_bytes(self._pipe(graph, "png", foreign_keys))

    def _pipe(self, graph: graphviz.Digraph, output_format: str, foreign_keys: list[ForeignKey]) -> bytes:
        if not foreign_keys:
            return graph.pipe(format=output_format)
        layout = graph.pipe(format="dot", encoding="utf-8").replace("\\\n", "")
        return graphviz.Source(EDGE_POSITION.sub(self._anchored_edge_position, layout)).pipe(format=output_format, engine="neato", neato_no_op=2)

    def _anchored_edge_position(self, match: re.Match[str]) -> str:
        tokens = match["value"].split()
        tips = {token[0]: token[2:] for token in tokens if token.startswith(ARROW_TIP_PREFIXES)}
        spline = [token for token in tokens if not token.startswith(ARROW_TIP_PREFIXES)]
        if self._distance(tips["s"], spline[0]) > self._distance(tips["s"], spline[-1]):
            tips = {"s": tips["e"], "e": tips["s"]}
        return f'pos="s,{tips["s"]} e,{tips["e"]} {" ".join(spline)}"'

    def _distance(self, first: str, second: str) -> float:
        return math.dist(tuple(map(float, first.split(","))), tuple(map(float, second.split(","))))

    def _graph(self, schema: str, tables: dict[str, list[ColumnInfo]], foreign_keys: list[ForeignKey]) -> graphviz.Digraph:
        graph = graphviz.Digraph(name=schema)
        graph.attr(rankdir="LR", splines="ortho", nodesep="0.5", ranksep="1.0", pad="0.3", bgcolor="white", fontname=FONT, fontsize="18")
        graph.attr(label=f"schema {schema}", labelloc="t")
        graph.attr("node", shape="plain", fontname=FONT, fontsize="11")
        graph.attr("edge", color=BORDER_COLOR, penwidth="1.3", dir="none")
        for table, columns in tables.items():
            graph.node(table, label=self._table_label(table, columns))
        for key in foreign_keys:
            graph.edge(key.parent_table, key.child_table, dir="both", arrowtail=key.parent_symbol, arrowhead=key.child_symbol)
        self._arrange_isolated_tables(graph, tables, foreign_keys)
        return graph

    def _arrange_isolated_tables(self, graph: graphviz.Digraph, tables: dict[str, list[ColumnInfo]], foreign_keys: list[ForeignKey]) -> None:
        connected = {table for foreign_key in foreign_keys for table in (foreign_key.parent_table, foreign_key.child_table)}
        isolated = [table for table in tables if table not in connected]
        for index in range(len(isolated) - 1):
            if (index + 1) % ISOLATED_TABLES_PER_ROW:
                graph.edge(isolated[index], isolated[index + 1], style="invis")

    def _table_label(self, table: str, columns: list[ColumnInfo]) -> str:
        header = f'<TR><TD COLSPAN="3" BGCOLOR="{HEADER_COLOR}" ALIGN="CENTER"><FONT COLOR="white"><B>{escape(table)}</B></FONT></TD></TR>'
        rows = "".join(self._column_row(column) for column in columns)
        return f'<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="4" COLOR="{BORDER_COLOR}">{header}{rows}</TABLE>>'

    def _column_row(self, column: ColumnInfo) -> str:
        marker = f'<FONT COLOR="{KEY_COLOR}"><B>{column.key_marker}</B></FONT>' if column.key_marker else ""
        name = f"<B>{escape(column.name)}</B>" if column.is_primary_key else escape(column.name)
        data_type = f'<FONT COLOR="{TYPE_COLOR}">{escape(column.data_type)}</FONT>'
        return f'<TR><TD ALIGN="LEFT">{marker}</TD><TD ALIGN="LEFT">{name}</TD><TD ALIGN="LEFT">{data_type}</TD></TR>'
