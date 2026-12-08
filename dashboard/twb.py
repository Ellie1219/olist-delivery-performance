import re
"""Small Tableau .twb generator (format matched to a Tableau Public 2025.3 workbook).

One CSV + .hyper extract per datasource, simple worksheets, one styled dashboard
with a header band, KPI cards and white chart cards on a light background.
"""
import uuid
from xml.sax.saxutils import quoteattr as q, escape

BUILD = "2025.3.1 (20253.25.1210.1815)"
MANIFEST = """<document-format-change-manifest>
<AnimationOnByDefault /><MarkAnimation /><ObjectModelEncapsulateLegacy /><ObjectModelExtractV2 /><ObjectModelTableType />
<SchemaViewerObjectModel /><SheetIdentifierTracking /><_.fcp.VConnDownstreamExtractsWithWarnings.true...VConnDownstreamExtractsWithWarnings />
<WindowsPersistSimpleIdentifiers />
</document-format-change-manifest>"""
CARDS = ("<cards><edge name='left'><strip size='160'><card type='pages' /><card type='filters' /><card type='marks' /></strip></edge>"
         "<edge name='top'><strip size='2147483647'><card type='columns' /></strip><strip size='2147483647'><card type='rows' /></strip>"
         "<strip size='31'><card type='title' /></strip></edge></cards>")
FONT = "Tableau Book"


def _uid():
    return "{" + str(uuid.uuid4()).upper() + "}"


class DS:
    def __init__(self, key, directory, filename, cols):
        """cols: list of (name, datatype, role, caption, default_format or None)."""
        self.name = f"federated.{key}"
        self.conn = f"textscan.{key}"
        self.caption = filename.rsplit(".", 1)[0]
        self.directory, self.filename = directory, filename
        self.cols = [(c + (None,) * (5 - len(c))) for c in cols]
        self.calcs = []        # (name, caption, formula, datatype, fmt)
        self.palettes = {}     # instance name -> {member: hex}
        self.oid = f"{filename}_{uuid.uuid4().hex.upper()}"

    def calc(self, name, caption, formula, datatype="real", fmt=None):
        self.calcs.append((name, caption, formula, datatype, fmt))

    def param_filter(self, col, param):
        name = f"Calculation_{col}_matches_{param.key}"
        if not any(c[0] == name for c in self.calcs):
            self.calc(name, f"{col} matches {param.caption}", f"[{col}] = [Parameters].[{param.name}]", "boolean")
        self.param_refs = getattr(self, 'param_refs', {})
        self.param_refs[name] = param
        return name

    def palette(self, inst, mapping):
        self.palettes[inst[0]] = mapping
        self.pal_insts = getattr(self, 'pal_insts', []) + [inst]

    def _col(self, n, dt, role, cap, fmt):
        typ = "quantitative" if role == "measure" else ("ordinal" if dt == "date" else "nominal")
        c = f" caption={q(cap)}" if cap else ""
        f = f" default-format={q(fmt)}" if fmt else ""
        used = getattr(self, "used", None)
        h = " hidden='true'" if used is not None and n not in used else ""
        sr = getattr(self, "semantic", {}).get(n)
        sr = f" semantic-role={q(sr)}" if sr else ""
        return f"<column{c} datatype={q(dt)}{f}{h} name={q('[' + n + ']')} role={q(role)}{sr} type={q(typ)} />"

    def _calc(self, n, cap, formula, dt, fmt):
        f = f" default-format={q(fmt)}" if fmt else ""
        role, typ = ("dimension", "nominal") if dt in ("boolean", "string") else ("measure", "quantitative")
        if n in getattr(self, "agg_strings", ()):   # text built from aggregates, e.g. IIF(SUM(...) > x, 'A', 'B')
            role, typ = "measure", "nominal"
        return (f"<column caption={q(cap)} datatype={q(dt)}{f} name={q('[' + n + ']')} role='{role}' type='{typ}'>"
                f"<calculation class='tableau' formula={q(formula)} /></column>")

    def col_xml(self, n):
        for c in self.cols:
            if c[0] == n:
                return self._col(*c)
        for c in self.calcs:
            if c[0] == n:
                return self._calc(*c)
        raise KeyError(n)

    def _relation(self):
        return (f"<relation connection={q(self.conn)} name={q(self.filename)} table={q('[' + self.filename.replace('.', '#') + ']')} type='table'>"
                "<columns character-set='UTF-8' header='yes' locale='en' separator=','>"
                + "".join(f"<column datatype={q(c[1])} name={q(c[0])} ordinal='{i}' />" for i, c in enumerate(self.cols))
                + "</columns></relation>")

    def xml(self):
        out = [f"<datasource caption={q(self.caption)} inline='true' name={q(self.name)} version='18.1'>",
               "<connection class='federated'><named-connections>",
               f"<named-connection caption={q(self.caption)} name={q(self.conn)}>",
               f"<connection class='textscan' directory={q(self.directory)} filename={q(self.filename)} password='' server='' />",
               "</named-connection></named-connections>", self._relation(), "</connection>",
               "<aliases enabled='yes' />",
               f"<column caption={q(self.filename)} datatype='table' hidden='true' name={q('[__tableau_internal_object_id__].[' + self.oid + ']')} role='measure' type='quantitative' />"]
        out += [self._col(*c) for c in self.cols]
        out += [self._calc(*c) for c in self.calcs]
        for inst, col, der, typ in getattr(self, 'pal_insts', []):
            out.append(f"<column-instance column={q('[' + col + ']')} derivation={q(der)} name={q('[' + inst + ']')} pivot='key' type={q(typ)} />")
        hyper = self.directory + "/" + self.caption + ".hyper"
        out.append(f"<extract count='-1' enabled='true' object-id='' units='records'>"
                   f"<connection access_mode='readonly' author-locale='en_US' class='hyper' dbname={q(hyper)} default-settings='hyper' schema='Extract' sslmode='' tablename='Extract' update-time='12/05/2026 08:30:00 AM' username='tableau_internal_user'>"
                   "<relation name='Extract' table='[Extract].[Extract]' type='table' /></connection></extract>")
        out.append("<layout dim-ordering='alphabetic' measure-ordering='alphabetic' show-structure='true' />")
        if self.palettes:
            out.append("<style>")
            for inst, mapping in self.palettes.items():
                out.append(f"<style-rule element='mark'><encoding attr='color' field={q('[' + inst + ']')} type='palette'>")
                for member, hexc in mapping.items():
                    out.append(f"<map to={q(hexc)}><bucket>{escape(chr(34) + member + chr(34))}</bucket></map>")
                out.append("</encoding></style-rule>")
            out.append("</style>")
        out.append(f"<semantic-values><semantic-value key='[Country].[Name]' value='&quot;{getattr(self, 'country', 'Australia')}&quot;' /></semantic-values>")
        out.append(f"<object-graph><objects><object caption={q(self.filename)} id={q(self.oid)}><properties context=''>{self._relation()}</properties>"
                   "<properties context='extract'><relation name='Extract' table='[Extract].[Extract]' type='table' /></properties></object></objects></object-graph>")
        out.append("</datasource>")
        return "\n".join(out)

    def write_hyper(self, csv_path, out_path):
        import datetime
        import pandas as pd
        from tableauhyperapi import (HyperProcess, Telemetry, Connection, CreateMode, TableDefinition,
                                     SqlType, TableName, Inserter)
        T = {"string": SqlType.text(), "real": SqlType.double(), "integer": SqlType.big_int(), "date": SqlType.date()}
        df = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
        table = TableDefinition(TableName("Extract", "Extract"), [TableDefinition.Column(c[0], T[c[1]]) for c in self.cols])
        rows = []
        for rec in df[[c[0] for c in self.cols]].itertuples(index=False):
            row = []
            for v, c in zip(rec, self.cols):
                dt = c[1]
                if v == "":
                    row.append(None)
                elif dt == "real":
                    row.append(float(v))
                elif dt == "integer":
                    row.append(int(float(v)))
                elif dt == "date":
                    row.append(datetime.date.fromisoformat(v[:10]))
                else:
                    row.append(v)
            rows.append(row)
        with HyperProcess(Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU) as hp:
            with Connection(hp.endpoint, out_path, CreateMode.CREATE_AND_REPLACE) as con:
                con.catalog.create_schema("Extract")
                con.catalog.create_table(table)
                with Inserter(con, table) as ins:
                    ins.add_rows(rows)
                    ins.execute()


# field instances: (instance name, column, derivation, type)
def dim(n):   return (f"none:{n}:nk", n, "None", "nominal")
def day(n):   return (f"tdy:{n}:qk", n, "Day-Trunc", "quantitative")
def month(n): return (f"tmn:{n}:qk", n, "Month-Trunc", "quantitative")
def agg(fn, n):
    return ({"avg": f"avg:{n}:qk", "sum": f"sum:{n}:qk", "min": f"min:{n}:qk", "usr": f"usr:{n}:qk"}[fn], n,
            {"avg": "Avg", "sum": "Sum", "min": "Min", "usr": "User"}[fn], "quantitative")


class Sheet:
    def __init__(self, name, ds, rows, cols, mark="Automatic", color=None, label=None, size=None,
                 tooltip=(), filters=(), sort=None, title=None, mark_color=None, include_zero=True, axis_range=None,
                 hide_axis_title=False, param_filters=(), hide_axes=False, uses_params=(), tooltip_text=None, detail=(), wedge=None, markers=False, topn=None, ref_lines=(), big_label=None, mark_size=None, show_tooltip=True, row_header_width=None, hide_col_header=False, ref_label=None, after=None):
        self.__dict__.update(locals())

    def ref(self, inst):
        return f"[{self.ds.name}].[{inst[0]}]"

    def xml(self):
        ds = self.ds
        insts = {}
        for i in list(self.rows) + list(self.cols) + [self.color, self.label, self.size, self.wedge] + list(self.tooltip) + list(self.detail) + [f[0] for f in self.filters]:
            if i:
                insts[i[0]] = i
        if self.sort:
            insts[self.sort[1][0]] = self.sort[1]
        if self.topn:
            insts[self.topn[0][0]] = self.topn[0]
        pf = [dim(n) for n in self.param_filters]
        for i in pf:
            insts[i[0]] = i
        params = []
        for n in self.param_filters:
            ps = ds.param_refs[n]
            for p in (ps if isinstance(ps, (list, tuple)) else [ps]):
                if p not in params:
                    params.append(p)
        for _rl_inst, p in self.ref_lines:
            if p not in params:
                params.append(p)
        for p in self.uses_params:
            if p not in params:
                params.append(p)
        out = [f"<worksheet name={q(self.name)}>"]
        if self.title:
            if isinstance(self.title, str):
                body = f"<run bold='true' fontcolor='#191919' fontname={q(FONT)} fontsize='11'>{escape(self.title)}</run>"
            else:
                body = "<run>Æ&#10;</run>".join("".join(run(*x) for x in r) if isinstance(r, list) else run(*r) for r in self.title)
            if self.big_label:   # KPI: caption line, then the live number as a field inside the title
                size_, col_ = self.big_label
                body += "<run>Æ&#10;</run>" + run("<" + self.ref(self.label) + ">", size_, col_, True)
            if self.after:       # small text after the number on the same line, e.g. the latest month against the month before
                body += run("\u00a0\u00a0\u00b7\u00a0\u00a0", 12, "#9aa0a6") + "".join(run(*x) for x in self.after)
            out.append(f"<layout-options><title><formatted-text>{body}</formatted-text></title></layout-options>")
        out += ["<table><view>", f"<datasources><datasource caption={q(ds.caption)} name={q(ds.name)} />"
                + ("<datasource name='Parameters' />" if params else "") + "</datasources>"]
        if self.mark == "Multipolygon":
            out.append("<mapsources><mapsource name='Tableau' /></mapsources>")
        if params:
            out.append("<datasource-dependencies datasource='Parameters'>" + "".join(p.column_xml() for p in params) + "</datasource-dependencies>")
        out.append(f"<datasource-dependencies datasource={q(ds.name)}>")
        cols = {i[1] for i in insts.values()}
        for name, _cap, formula, _dt, _fmt in ds.calcs:     # a calculation also needs the columns it reads
            if name in cols:
                cols |= {r for r in re.findall(r"\[([^\]]+)\]", formula) if any(c[0] == r for c in ds.cols)}
        for c in sorted(cols):
            out.append(ds.col_xml(c))

        for inst, col, der, typ in insts.values():
            out.append(f"<column-instance column={q('[' + col + ']')} derivation={q(der)} name={q('[' + inst + ']')} pivot='key' type={q(typ)} />")
        out.append("</datasource-dependencies>")
        for inst, members in self.filters:
            out.append(f"<filter class='categorical' column={q(self.ref(inst))}>")
            if len(members) == 1:
                out.append(f"<groupfilter function='member' level={q('[' + inst[0] + ']')} member={q(chr(34) + members[0] + chr(34))} user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate' />")
            else:
                out.append("<groupfilter function='union' user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate'>")
                for m in members:
                    out.append(f"<groupfilter function='member' level={q('[' + inst[0] + ']')} member={q(chr(34) + m + chr(34))} />")
                out.append("</groupfilter>")
            out.append("</filter>")
        if self.topn:
            tinst, cnt, expr = self.topn
            out.append(f"<filter class='categorical' column={q(self.ref(tinst))}>"
                       f"<groupfilter count='{cnt}' end='top' function='end' units='records' user:ui-marker='end' user:ui-top-by-field='true'>"
                       f"<groupfilter direction='DESC' expression={q(expr)} function='order' user:ui-marker='order'>"
                       f"<groupfilter function='level-members' level={q('[' + tinst[0] + ']')} user:ui-enumeration='all' user:ui-marker='enumerate' />"
                       "</groupfilter></groupfilter></filter>")
        ctx = " context='true'" if self.topn else ""   # top-N must be ranked within the selected months
        for inst in pf:
            out.append(f"<filter class='categorical'{ctx} column={q(self.ref(inst))}><groupfilter function='member' level={q('[' + inst[0] + ']')} member='true' user:ui-domain='database' user:ui-enumeration='inclusive' user:ui-marker='enumerate' /></filter>")
        if self.sort:
            target, by, direction = self.sort
            out.append(f"<sort class='computed' column={q(self.ref(target))} direction={q(direction)} using={q(self.ref(by))} />")
        sl = [f[0] for f in self.filters] + pf + ([self.topn[0]] if self.topn else [])
        if sl:
            out.append("<slices>" + "".join(f"<column>{escape(self.ref(i))}</column>" for i in sl) + "</slices>")
        out.append("<aggregation value='true' /></view>")
        # table-level style: quiet gridlines, optional axis without zero / without title
        out.append("<style>")
        out.append("<style-rule element='gridline'><format attr='stroke-size' value='0' /><format attr='line-visibility' value='off' /></style-rule>")
        out.append("<style-rule element='zeroline'><format attr='stroke-color' value='#d0d0d0' /></style-rule>")
        axis_bits = []
        for shelf, scope in [(self.rows, "rows"), (self.cols, "cols")]:
            for inst in shelf:
                if inst[3] == "quantitative":
                    if self.axis_range and not inst[0].startswith(("tdy", "tmn")):
                        lo, hi = self.axis_range
                        axis_bits.append(f"<encoding attr='space' class='0' field={q(self.ref(inst))} field-type='quantitative' max='{hi}' min='{lo}' range-type='fixed' scope={q(scope)} type='space' />")
                    if self.hide_axes:
                        axis_bits.append(f"<format attr='display' class='0' field={q(self.ref(inst))} scope={q(scope)} value='false' />")
                    if self.hide_axis_title:
                        axis_bits.append(f"<format attr='title' class='0' field={q(self.ref(inst))} scope={q(scope)} value='' />")
        if axis_bits:
            out.append("<style-rule element='axis'>" + "".join(axis_bits) + "</style-rule>")
        if self.ref_lines:
            out.append("<style-rule element='refline'>" + "".join(
                f"<format attr='stroke-color' id='refline{i_}' value='#e8590c' /><format attr='stroke-size' id='refline{i_}' value='2' />"
                f"<format attr='line-pattern-only' id='refline{i_}' value='dashed' />" for i_ in range(len(self.ref_lines))) + "</style-rule>")
        if self.hide_col_header:
            out.append(f"<style-rule element='header'><format attr='height' field={q(self.ref(self.cols[0]))} value='1' /></style-rule>")
            out.append("<style-rule element='worksheet'><format attr='display-field-labels' scope='cols' value='false' /></style-rule>")
        if self.row_header_width:
            out.append(f"<style-rule element='header'><format attr='width' field={q(self.ref(self.rows[0]))} value='{self.row_header_width}' /></style-rule>")
        if self.mark == "Multipolygon":
            out.append("<style-rule element='map'><format attr='washout' value='0.0' /></style-rule>")
        out.append("<style-rule element='worksheet'><format attr='font-family' value='Tableau Book' /></style-rule>")
        out.append("</style>")
        out.append(f"<panes><pane selection-relaxation-option='selection-relaxation-allow'><view><breakdown value='auto' /></view><mark class={q(self.mark)} />")
        enc = []
        if self.color: enc.append(f"<color column={q(self.ref(self.color))} />")
        if self.size: enc.append(f"<size column={q(self.ref(self.size))} />")
        if self.wedge: enc.append(f"<wedge-size column={q(self.ref(self.wedge))} />")
        for d_ in self.detail: enc.append(f"<lod column={q(self.ref(d_))} />")
        if self.mark == "Multipolygon": enc.append(f"<geometry column={q(f'[{ds.name}].[Geometry (generated)]')} />")
        if self.label: enc.append(f"<text column={q(self.ref(self.label))} />")
        for t in self.tooltip: enc.append(f"<tooltip column={q(self.ref(t))} />")
        if enc:
            out.append("<encodings>" + "".join(enc) + "</encodings>")
        for i_, (rinst, p) in enumerate(self.ref_lines):
            out.append(f"<reference-line axis-column={q(self.ref(rinst))} enable-instant-analytics='true' formula='min' id='refline{i_}' "
                       f"label={q(self.ref_label or '')} label-type={q('custom' if self.ref_label else 'none')} scope='per-table' value-column={q('[Parameters].[' + p.name + ']')} z-order='{i_ + 1}' />")
        if self.tooltip_text:
            parts = []
            for piece in self.tooltip_text:
                if isinstance(piece, tuple):
                    parts.append(f"<run bold='true'>{escape('<' + self.ref(piece) + '>')}</run>")
                elif piece == "\n":
                    parts.append("<run>Æ&#10;</run>")
                else:
                    parts.append(f"<run>{escape(piece)}</run>")
            out.append("<customized-tooltip><formatted-text>" + "".join(parts) + "</formatted-text></customized-tooltip>")
        if self.big_label:   # (size, colour) for a KPI number shown as a text mark
            size_, col_ = self.big_label
            out.append("<customized-label><formatted-text><run> </run></formatted-text></customized-label>")
        pane_fmt = []
        if self.label and self.mark != "Text":
            pane_fmt.append("<format attr='mark-labels-show' value='true' />")
            if self.mark == "Circle":   # scatter: drop a label rather than print it on top of another
                pane_fmt.append("<format attr='mark-labels-cull' value='true' />")
            if self.hide_col_header:     # dense bars: let the few labels run over neighbouring bars
                pane_fmt.append("<format attr='mark-labels-cull' value='false' />")
        if self.mark_color:
            pane_fmt.append(f"<format attr='mark-color' value={q(self.mark_color)} />")
        if self.mark == "Line" and not self.mark_size:
            pane_fmt.append("<format attr='size' value='1.5' />")
        if self.mark_size:
            pane_fmt.append(f"<format attr='size' value='{self.mark_size}' />")
        if self.markers:
            pane_fmt.append("<format attr='mark-markers-mode' value='all' />")
        if pane_fmt:
            out.append("<style><style-rule element='mark'>" + "".join(pane_fmt) + "</style-rule></style>")
        out.append("</pane></panes>")
        if self.mark == "Multipolygon":
            out.append("<rows>" + escape(f"[{ds.name}].[Latitude (generated)]") + "</rows>")
            out.append("<cols>" + escape(f"[{ds.name}].[Longitude (generated)]") + "</cols>")
        else:
            out.append("<rows>" + escape(" / ".join(self.ref(r) for r in self.rows)) + "</rows>")
            out.append("<cols>" + escape(" / ".join(self.ref(c) for c in self.cols)) + "</cols>")
        out.append("</table>")
        out.append(f"<simple-id uuid='{_uid()}' />")
        out.append("</worksheet>")
        return "\n".join(out)


# Colours for the dashboard frame. A build script can replace entries before calling workbook_multi.
THEME = dict(page="#f3f5f8", card="#ffffff", card_border="#e3e6ea",
             header_bg="#0e3d7e", header_title="#ffffff", header_sub="#e3edf9", accent_strip=None,
             number="#0e3d7e", caption="#333333", text="#191919", muted="#555555")


def _card_style(bg=None, border=None, padding=10, margin=6):
    bg = bg or THEME["card"]
    border = border or THEME["card_border"]
    return ("<zone-style>"
            f"<format attr='border-color' value={q(border)} /><format attr='border-style' value='solid' /><format attr='border-width' value='1' />"
            f"<format attr='margin' value='{margin}' /><format attr='padding' value='{padding}' />"
            f"<format attr='background-color' value={q(bg)} /></zone-style>")


def workbook(datasources, sheets, dashboard_name, title, subtitle, kpis, layout, size=(1200, 900)):
    """kpis: list of (big_text, caption) shown as cards.
    layout: list of (sheet_name, x, y, w, h) in 0-100000 units."""
    out = ["<?xml version='1.0' encoding='utf-8' ?>", "<!-- build 20253.25.1210.1815 -->",
           f"<workbook original-version='18.1' source-build={q(BUILD)} source-platform='mac' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>",
           MANIFEST,
           "<preferences><preference name='ui.encoding.shelf.height' value='24' /><preference name='ui.shelf.height' value='26' /></preferences>",
           "<datasources>"]
    out += [d.xml() for d in datasources]
    out += ["</datasources>", "<worksheets>"] + [s.xml() for s in sheets] + ["</worksheets>"]
    w, h = size
    out += ["<dashboards>", f"<dashboard name={q(dashboard_name)}>",
            "<style><style-rule element='table'><format attr='background-color' value='#f3f5f8' /></style-rule></style>",
            f"<size maxheight='{h}' maxwidth='{w}' minheight='{h}' minwidth='{w}' />",
            "<zones><zone h='100000' id='1' type='layout-basic' w='100000' x='0' y='0'>"]
    zid = 2
    # header band
    out.append(f"<zone h='9000' id='{zid}' type='text' w='100000' x='0' y='0'><formatted-text>"
               f"<run bold='true' fontcolor='#ffffff' fontname={q(FONT)} fontsize='18'>{escape(title)}</run><run>Æ&#10;</run>"
               f"<run fontcolor='#cfe0f5' fontname={q(FONT)} fontsize='10'>{escape(subtitle)}</run></formatted-text>"
               f"{_card_style(bg='#0e3d7e', border='#0e3d7e', padding=14, margin=0)}</zone>")
    zid += 1
    # KPI cards
    n = len(kpis)
    kw = 100000 // n
    for i, (big, cap) in enumerate(kpis):
        out.append(f"<zone h='12000' id='{zid}' type='text' w='{kw}' x='{i * kw}' y='9000'><formatted-text>"
                   f"<run bold='true' fontcolor='#0e3d7e' fontname={q(FONT)} fontsize='24'>{escape(big)}</run><run>Æ&#10;</run>"
                   f"<run fontcolor='#555555' fontname={q(FONT)} fontsize='10'>{escape(cap)}</run></formatted-text>"
                   f"{_card_style(padding=12, margin=6)}</zone>")
        zid += 1
    for name, x, y, ww, hh in layout:
        out.append(f"<zone h='{hh}' id='{zid}' name={q(name)} show-title='true' w='{ww}' x='{x}' y='{y}'>{_card_style()}</zone>")
        zid += 1
    out += ["</zone></zones>", f"<simple-id uuid='{_uid()}' />", "</dashboard>", "</dashboards>", "<windows source-height='30'>"]
    for s_ in sheets:
        out.append(f"<window class='worksheet' name={q(s_.name)}>{CARDS}<simple-id uuid='{_uid()}' /></window>")
    out.append(f"<window class='dashboard' maximized='true' name={q(dashboard_name)}><viewpoints>"
               + "".join(f"<viewpoint name={q(s_.name)} />" for s_ in sheets)
               + f"</viewpoints><active id='-1' /><simple-id uuid='{_uid()}' /></window>")
    out += ["</windows>", "</workbook>"]
    return "\n".join(out)


class Param:
    def __init__(self, key, name, caption, values, default):
        self.key, self.name, self.caption, self.values, self.default = key, name, caption, values, default

    def column_xml(self):
        qv = lambda v: q('"' + v + '"')
        return (f"<column caption={q(self.caption)} datatype='string' name={q('[' + self.name + ']')} param-domain-type='list' role='measure' type='nominal' value={qv(self.default)}>"
                f"<calculation class='tableau' formula={qv(self.default)} />"
                "<members>" + "".join(f"<member value={qv(v)} />" for v in self.values) + "</members></column>")


class RangeParam:
    def __init__(self, key, name, caption, default, lo, hi, step, fmt):
        self.key, self.name, self.caption = key, name, caption
        self.default, self.lo, self.hi, self.step, self.fmt = default, lo, hi, step, fmt

    def column_xml(self):
        v = repr(float(self.default))
        return (f"<column caption={q(self.caption)} datatype='real' default-format={q(self.fmt)} name={q('[' + self.name + ']')} param-domain-type='range' role='measure' type='quantitative' value={q(v)}>"
                f"<calculation class='tableau' formula={q(v)} />"
                f"<range granularity={q(repr(float(self.step)))} max={q(repr(float(self.hi)))} min={q(repr(float(self.lo)))} /></column>")


def params_ds(params):
    return ("<datasource hasconnection='false' inline='true' name='Parameters' version='18.1'><aliases enabled='yes' />"
            + "".join(p.column_xml() for p in params) + "</datasource>")


def _text_zone(zid, runs, x, y, w, h, style):
    body = "<run>Æ&#10;</run>".join(runs)
    return f"<zone h='{h}' id='{zid}' type='text' w='{w}' x='{x}' y='{y}'><formatted-text>{body}</formatted-text>{style}</zone>"


def run(text, size=10, color="#191919", bold=False):
    b = " bold='true'" if bold else ""
    return f"<run{b} fontcolor='{color}' fontname={q(FONT)} fontsize='{size}'>{escape(text)}</run>"


KEEP_FOR_ACTIONS = {"state", "state_code", "seller", "month"}   # fields that click-to-filter actions match on


def mark_used_fields(datasources, sheets):
    """Hide fields no sheet uses (Tableau's Workbook Optimizer flags them otherwise)."""
    for d in datasources:
        used = set()
        for s in sheets:
            if s.ds is not d:
                continue
            insts = list(s.rows) + list(s.cols) + [s.color, s.label, s.size, s.wedge] + list(s.tooltip) + list(s.detail) + [f[0] for f in s.filters]
            if s.sort:
                insts += [s.sort[0], s.sort[1]]
            used |= {i[1] for i in insts if i}
            used |= set(s.param_filters)
            if s.topn:
                used.add(s.topn[0][1])
                used |= set(re.findall(r"\[([^\]]+)\]", s.topn[2]))
        for name, _cap, formula, _dt, _fmt in d.calcs:
            if name in used:
                used |= set(re.findall(r"\[([^\]]+)\]", formula))
        d.used = used | KEEP_FOR_ACTIONS


def workbook_multi(datasources, sheets, dashboards, params=(), size=(1200, 900), actions=()):
    mark_used_fields(datasources, sheets)
    """dashboards: list of dict(name, title, subtitle, zones). zones items:
       ('kpi', big, caption, x, y, w, h) | ('sheet', name, x, y, w, h) |
       ('text', heading, [lines], x, y, w, h) | ('param', Param, x, y, w, h)"""
    out = ["<?xml version='1.0' encoding='utf-8' ?>", "<!-- build 20253.25.1210.1815 -->",
           f"<workbook original-version='18.1' source-build={q(BUILD)} source-platform='mac' version='18.1' xmlns:user='http://www.tableausoftware.com/xml/user'>",
           MANIFEST,
           "<preferences><preference name='ui.encoding.shelf.height' value='24' /><preference name='ui.shelf.height' value='26' /></preferences>",
           "<datasources>"]
    if params:
        out.append(params_ds(params))
    out += [d.xml() for d in datasources]
    out.append("</datasources>")
    if any(s_.mark == "Multipolygon" for s_ in sheets):
        out.append("<mapsources><mapsource name='Tableau' /></mapsources>")
    if actions:
        out.append("<actions>")
        for ai, a in enumerate(actions, 1):
            out.append(f"<action caption={q(a['caption'])} name={q(f'[Action{ai}]')}>"
                       "<activation auto-clear='true' type='on-select' />"
                       f"<source dashboard={q(a['dashboard'])} type='sheet' worksheet={q(a['source'])} />"
                       "<command command='tsc:tsl-filter'>"
                       + (f"<param name='exclude' value={q(','.join(a['exclude']))} />" if a.get('exclude') else "")
                       + "<param name='special-fields' value='all' />"
                       f"<param name='target' value={q(a['dashboard'])} />"
                       "</command></action>")
        out.append("</actions>")
    out += ["<worksheets>"] + [s.xml() for s in sheets] + ["</worksheets>", "<dashboards>"]
    W, H = size
    for db in dashboards:
        out += [f"<dashboard name={q(db['name'])}>",
                f"<style><style-rule element='table'><format attr='background-color' value='{THEME['page']}' /></style-rule></style>",
                f"<size maxheight='{H}' maxwidth='{W}' minheight='{H}' minwidth='{W}' />",
                "<zones><zone h='100000' id='1' type='layout-basic' w='100000' x='0' y='0'>"]
        zid = 2
        hh = db.get('header_h', 9000)
        out.append(_text_zone(zid, [run(db['title'], 20, THEME['header_title'], True), run(db['subtitle'], 12, THEME['header_sub'], True)], 0, 0, db.get('header_w', 100000), hh,
                              _card_style(bg=THEME['header_bg'], border=THEME['header_bg'], padding=6, margin=0)))
        zid += 1
        if THEME['accent_strip']:   # thin brand-colour line under the header
            out.append(f"<zone h='700' id='{zid}' type='text' w='100000' x='0' y='{hh - 700}'><formatted-text><run> </run></formatted-text>"
                       f"{_card_style(bg=THEME['accent_strip'], border=THEME['accent_strip'], padding=0, margin=0)}</zone>")
            zid += 1
        for z in db['zones']:
            kind = z[0]
            if kind == 'kpi':
                _, big, cap, x, y, w, h = z
                out.append(_text_zone(zid, [run(big, 20, THEME['number'], True), run(cap, 9, THEME['muted'])], x, y, w, h, _card_style(padding=6, margin=5)))
            elif kind == 'kpi3':
                _, big, lab, cap, x, y, w, h = z
                out.append(_text_zone(zid, [run(big, 20, THEME['number'], True), run(lab, 10, THEME['text'], True), run(cap, 9, THEME['muted'])], x, y, w, h, _card_style(padding=6, margin=5)))
            elif kind == 'chip':
                _, big, cap, x, y, w, h = z
                body = run(cap, 12, THEME['caption'], True) + '<run>Æ&#10;</run>' + run(big, 20, THEME['number'], True)
                out.append(f"<zone h='{h}' id='{zid}' type='text' w='{w}' x='{x}' y='{y}'><formatted-text>{body}</formatted-text>{_card_style(padding=4, margin=5)}</zone>")
            elif kind == 'text':
                _, head, lines, x, y, w, h = z
                runs = [run(head, 10, THEME['text'], True)] + [run(l, 9, THEME['caption']) for l in lines]
                out.append(_text_zone(zid, runs, x, y, w, h, _card_style(padding=8, margin=5)))
            elif kind == 'sheet':
                _, name, x, y, w, h = z
                out.append(f"<zone h='{h}' id='{zid}' name={q(name)} show-title='true' w='{w}' x='{x}' y='{y}'>{_card_style()}</zone>")
            elif kind == 'legend':   # colour legend of a sheet: ('legend', sheet name, field instance ref, x, y, w, h)
                _, name, ref, x, y, w, h = z
                out.append(f"<zone h='{h}' id='{zid}' name={q(name)} pane-specification-id='0' param={q(ref)} show-title='false' type-v2='color' w='{w}' x='{x}' y='{y}'>"
                           f"{_card_style(padding=2, margin=4)}</zone>")
            elif kind == 'param':
                _, p, x, y, w, h = z
                sty = _card_style(padding=4, margin=5)
                mode = 'slider' if isinstance(p, RangeParam) else 'compact'
                out.append(f"<zone h='{h}' id='{zid}' mode='{mode}' param={q('[Parameters].[' + p.name + ']')} type='paramctrl' w='{w}' x='{x}' y='{y}'>{sty}</zone>")
            zid += 1
        out += ["</zone></zones>", f"<simple-id uuid='{_uid()}' />", "</dashboard>"]
    out += ["</dashboards>", "<windows source-height='30'>"]
    for s_ in sheets:
        out.append(f"<window class='worksheet' hidden='true' name={q(s_.name)}>{CARDS}<simple-id uuid='{_uid()}' /></window>")
    for i, db in enumerate(dashboards):
        names = sorted({z[1] for z in db['zones'] if z[0] == 'sheet'})
        mx = " maximized='true'" if i == 0 else ""
        out.append(f"<window class='dashboard'{mx} name={q(db['name'])}><viewpoints>"
                   + "".join(f"<viewpoint name={q(n)}><zoom type='entire-view' /></viewpoint>" for n in names)
                   + f"</viewpoints><active id='-1' /><simple-id uuid='{_uid()}' /></window>")
    out += ["</windows>", "</workbook>"]
    return "\n".join(out)
