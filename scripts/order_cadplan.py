"""Compile cad-order-1 to a best-cad-mcp CADPlan in unscaled model coordinates."""
from collections import defaultdict

from ezdxf.units import unit_name

from deliver import digest, require, structured_order
from draw_from_order import build_drawing, check_drawing
from run import publish


class PlanSteps:
    def __init__(self):
        self.steps = []

    def add(self, op, args, *, after=(), capture=False):
        step_id = f"s{len(self.steps) + 1}"
        step = dict(step_id=step_id, op=op, args=args, writes=True, depends_on=list(after))
        if capture:
            step["save_as"] = "$" + step_id
            step["postconditions"] = [{"type": "exists", "target": "$" + step_id}]
        self.steps.append(step)
        return step_id

    def polyline(self, vertices, closed, layer, after):
        coordinates = [value for x, y, _ in vertices for value in (x, y)]
        return self.add("draw_polyline", dict(points=coordinates, closed=closed, layer=layer),
                        after=after, capture=True)

    def entity(self, entity, layer, create_layer):
        attrs = entity.dxf
        kind = entity.dxftype()
        after = [create_layer]
        if kind == "CIRCLE":
            args = dict(center_x=attrs.center.x, center_y=attrs.center.y, radius=attrs.radius, layer=layer)
            self.add("draw_circle", args, after=after, capture=True)
        elif kind == "LINE":
            args = dict(start_x=attrs.start.x, start_y=attrs.start.y, end_x=attrs.end.x, end_y=attrs.end.y, layer=layer)
            self.add("draw_line", args, after=after, capture=True)
        elif kind == "ARC":
            args = dict(center_x=attrs.center.x, center_y=attrs.center.y, radius=attrs.radius,
                        start_angle=attrs.start_angle % 360, end_angle=attrs.end_angle % 360, layer=layer)
            self.add("draw_arc", args, after=after, capture=True)
        elif kind == "LWPOLYLINE":
            vertices = entity.get_points("xyb")
            poly = self.polyline(vertices, entity.closed, layer, after)
            for index, (_, _, bulge) in enumerate(vertices):
                if bulge:
                    self.add("polyline_set_bulge", dict(handle="$" + poly, index=index, bulge=bulge),
                             after=[poly])
        elif kind == "HATCH":
            # A non-associative hatch retains its loop after its construction polyline is removed.
            border = self.polyline(entity.paths[0].vertices, True, layer, after)
            args = dict(pattern_name=attrs.pattern_name, associativity=False, layer=layer)
            hatch = self.add("add_hatch", args, after=after, capture=True)
            loop = self.add("hatch_add_boundary", dict(handle="$" + hatch, boundary_handles=["$" + border]),
                            after=[hatch, border])
            self.add("delete_entity", {"handle": "$" + border}, after=[loop])
        elif kind == "DIMENSION" and entity.dimtype == 0:
            p, q, line = attrs.defpoint2, attrs.defpoint3, attrs.defpoint
            args = dict(x1=p.x, y1=p.y, x2=q.x, y2=q.y, text_x=line.x, text_y=line.y,
                        rotation=attrs.angle, layer=layer)
            self.add("add_rotated_dimension", args, after=after, capture=True)
        elif kind == "DIMENSION" and entity.dimtype == 3:
            p, q = attrs.defpoint, attrs.defpoint4
            args = dict(chord1_x=p.x, chord1_y=p.y, chord2_x=q.x, chord2_y=q.y, layer=layer)
            self.add("add_diametric_dimension", args, after=after, capture=True)
        else:
            raise ValueError("Unsupported entity in native drawing recipe: " + kind)


def compile_order(raw):
    order, rows = structured_order(raw)
    model = build_drawing(order, rows)
    check_drawing(model, order, rows)
    grouped = defaultdict(list)
    for entity in model.modelspace():
        grouped[entity.dxf.layer.casefold()].append(entity)
    insunits = order["units"]
    variables = dict(insunits=insunits, geometry_tolerance=order["geometry_tolerance"],
                     source_sha256=digest(raw), scope=order.get("scope", "declared-features"))
    if order.get("pending_review"):
        variables["pending_review"] = order["pending_review"]
    plan = PlanSteps()
    constraints = []
    for row in rows.values():
        for rule in row["checks"]:
            first = len(plan.steps)
            if rule["kind"] != "cut-clearance":
                name = rule["layer"]
                # Literal layer names such as "$slot" must survive DSL variable resolution.
                key = f"layer_{len(constraints) + 1}"
                variables[key] = name
                layer = "$" + key
                entities = grouped.pop(name.casefold())
                layer_args = {"name": layer}
                if rule["kind"] == "line-set":
                    layer_args["linetype"] = rule["linetype"].upper()
                make_layer = plan.add("create_layer", layer_args)
                for entity in entities:
                    plan.entity(entity, layer, make_layer)
            constraints.append(dict(requirement_id=row["id"], locator=row["locator"],
                                    check=rule, step_ids=[s["step_id"] for s in plan.steps[first:]]))
    require(not grouped, "Unmapped modelspace entities")
    return dict(plan_id="order-" + variables["source_sha256"], description="Native modelspace from cad-order-1",
                units={1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}.get(insunits, unit_name(insunits)),
                variables=variables, constraints=constraints, steps=plan.steps, risk_level="medium",
                requires_confirmation=True)


def validate_plan(plan):
    from companion import validate
    if not isinstance(plan, dict) or not plan.get("steps"):
        raise ValueError("A non-empty CADPlan is required")
    return validate(plan)


def write_plan(source, output):
    require(output.suffix.lower() == ".json", "CADPlan output must be a new .json file")
    plan = compile_order(source.read_bytes())
    runtime = validate_plan(plan)
    output.parent.mkdir(parents=True, exist_ok=True)
    publish(output, plan)
    print(f"best-cad-mcp {runtime['version']} self-test PASS. CADPlan validated and dry-run: {len(plan['steps'])} steps. AutoCAD: NOT_TESTED.")
