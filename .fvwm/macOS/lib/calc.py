"""Sums, percentages and unit conversion for Spotlight, without eval()."""
import ast
import math
import operator
import re

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
       ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {n: getattr(math, n) for n in ("sqrt", "sin", "cos", "tan", "log",
                                       "log10", "exp", "floor", "ceil")}
ERRORS = (ValueError, SyntaxError, ArithmeticError, TypeError, RecursionError,
          MemoryError)

# Each kind of unit: names and size relative to the first line's base unit.
UNITS = [
    {"mm millimeter millimetre": 1e-3, "cm centimeter centimetre": .01,
     "m meter metre": 1, "km kilometer kilometre kms": 1e3,
     "in inch inches \"": .0254, "ft foot feet '": .3048, "yd yard": .9144,
     "mi mile": 1609.344, "nmi": 1852, "um micron micrometer": 1e-6,
     "nm nanometer": 1e-9, "ly lightyear": 9.4607304725808e15},
    {"mg milligram": 1e-6, "g gram": 1e-3, "kg kilogram kilo kgs": 1,
     "t tonne": 1e3, "oz ounce": .028349523125, "lb pound lbs": .45359237,
     "st stone": 6.35029318, "ton": 907.18474},
    {"ml milliliter millilitre": 1e-3, "cl centiliter": .01,
     "l liter litre": 1, "m3": 1e3, "tsp teaspoon": .00492892159375,
     "tbsp tablespoon": .01478676478125, "floz": .0295735295625,
     "cup": .2365882365, "pt pint": .473176473, "qt quart": .946352946,
     "gal gallon": 3.785411784},                # US measures
    {"m2 sqm": 1, "km2 sqkm": 1e6, "cm2": 1e-4, "ha hectare": 1e4,
     "sqft ft2": .09290304, "sqin in2": .00064516, "sqyd": .83612736,
     "acre": 4046.8564224, "sqmi mi2": 2589988.110336},
    {"m/s mps": 1, "km/h kmh kph": 1 / 3.6, "mph mi/h": .44704,
     "knot kn kt": 1852 / 3600, "ft/s fps": .3048},
    {"ms millisecond": 1e-3, "s sec second": 1, "min minute": 60,
     "h hr hour": 3600, "day d": 86400, "week wk": 604800,
     "month": 2629746, "year yr": 31556952},
    {"bit": .125, "b byte": 1, "kb kilobyte": 1e3, "mb megabyte": 1e6,
     "gb gigabyte": 1e9, "tb terabyte": 1e12, "pb petabyte": 1e15,
     "kib": 2**10, "mib": 2**20, "gib": 2**30, "tib": 2**40,
     "kbit": 125, "mbit": 125e3, "gbit": 125e6},
    {"j joule": 1, "kj kilojoule": 1e3, "cal calorie": 4.184,
     "kcal": 4184, "wh": 3600, "kwh": 3.6e6, "btu": 1055.05585262},
    {"w watt": 1, "kw kilowatt": 1e3, "mw megawatt": 1e6,
     "hp horsepower": 745.69987158227},
    {"pa pascal": 1, "hpa": 100, "kpa": 1e3, "bar": 1e5, "mbar": 100,
     "psi": 6894.757293168, "atm": 101325, "mmhg": 133.322387415},
    {"deg degree \u00b0": math.pi / 180, "rad radian": 1},
]
TEMPS = {n: k for k, names in {
    "\u00b0C": "c celsius centigrade \u00b0c degc",
    "\u00b0F": "f fahrenheit \u00b0f degf",
    "K": "k kelvin"}.items() for n in names.split()}
# Shown when only an amount is typed, such as "5 km".
USUAL = {"km": "mi", "mi": "km", "ft": "m", "cm": "in", "in": "cm",
         "yd": "m", "kg": "lb", "lb": "kg", "oz": "g", "g": "oz", "gal": "l",
         "l": "gal", "ml": "floz", "floz": "ml", "cup": "ml", "mph": "km/h",
         "km/h": "mph", "acre": "ha", "ha": "acre", "sqft": "m2",
         "m2": "sqft", "\u00b0C": "\u00b0F", "\u00b0F": "\u00b0C"}
LOOKUP = {}
for _kind, _table in enumerate(UNITS):
    for _names, _size in _table.items():
        _short = _names.split()[0]
        for _n in _names.split():
            LOOKUP[_n] = (_kind, _size, _short)
            if len(_n) > 2:
                LOOKUP.setdefault(_n + "s", (_kind, _size, _short))


def value(text):
    """The number a formula comes to; raises one of ERRORS if it is not one."""
    def ev(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and (abs(b) > 200 or abs(a) > 1e9):
                raise ValueError
            return OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in OPS:
            return OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Name) and n.id in ("pi", "e"):
            return getattr(math, n.id)
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id in FUNCS and not n.keywords):
            return FUNCS[n.func.id](*map(ev, n.args))
        raise ValueError
    if len(text) > 200:
        raise ValueError
    return ev(ast.parse(text.strip(), mode="eval").body)


def tidy(text):
    """Typed symbols and percentages, rewritten as a plain formula."""
    s = text.lower().replace("^", "**").replace("\u00d7", "*")
    s = s.replace("\u00f7", "/").replace("\u2212", "-")
    if not re.search(r"[a-z]", s):
        s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s)       # 1,200
    s = re.sub(r"(?<=[\d)])\s*x\s*(?=[\d(])", "*", s)       # 3 x 4
    num = r"(\d+\.?\d*|\.\d+)"
    s = re.sub(num + r"\s*%\s*of\b(.+)", r"(\1/100)*(\2)", s)
    # As on a calculator, 80 + 15% adds 15% of the 80.
    m = re.fullmatch(r"(.*[\d)%])\s*([-+])\s*" + num + r"\s*%\s*", s)
    if m:
        return f"({tidy(m[1])})*(1{m[2]}{m[3]}/100)"
    return re.sub(num + r"\s*%(?!\s*[\d.(a-z])", r"(\1/100)", s)


def show(v):
    if isinstance(v, complex) or v != v or v in (math.inf, -math.inf):
        raise ValueError
    if isinstance(v, float):
        return f"{v:,.10g}"
    return f"{v:,}"


def calculate(text):
    """The answer as text, or None if this does not look like a sum."""
    if len(text) > 120 or not re.search(r"\d.*[-+*/%^(x\u00d7\u00f7]|\(",
                                        text):
        return None
    try:
        return show(value(tidy(text)))
    except ERRORS:
        return None


def convert(text):
    """"5 km in miles", or just "5 km"; None if it is not a conversion."""
    s = re.sub(r"\s+", " ", text.strip().lower())
    s = s.replace("fl oz", "floz").replace("\u00b2", "2").replace("\u00b3", "3")
    s = re.sub(r"\b(?:sq|square) (\w+)", lambda m: {
        "ft": "sqft", "feet": "sqft", "foot": "sqft", "m": "m2",
        "meters": "m2", "metres": "m2", "miles": "sqmi", "mi": "sqmi",
        "km": "km2", "in": "sqin", "inches": "sqin", "yards": "sqyd",
        "yd": "sqyd"}.get(m[1], m[0]), s)
    unit = r"([a-z\u00b0/'\"]+[23]?)"
    m = re.fullmatch(r"([-+]?[\d.,*/() ]*[\d)]) ?" + unit
                     + r"(?: (?:in|to|as|into) " + unit + ")?", s)
    if not m:
        return None
    try:
        amount = value(tidy(m[1]))
    except ERRORS:
        return None
    a, b = m[2], m[3]
    if a in TEMPS and (b in TEMPS or not b):
        a = TEMPS[a]
        if not b and a == "K":
            return None
        b = TEMPS[b] if b else USUAL[a]
        c = {"\u00b0C": amount, "\u00b0F": (amount - 32) / 1.8,
             "K": amount - 273.15}[a]
        if c < -273.15 - 1e-9:
            return None
        v = {"\u00b0C": c, "\u00b0F": c * 1.8 + 32, "K": c + 273.15}[b]
        return f"{round(v, 2):,g} {b}"
    if a not in LOOKUP:
        return None
    kind, size, short = LOOKUP[a]
    b = b or USUAL.get(short)
    if b not in LOOKUP or LOOKUP[b][0] != kind:
        return None
    v = amount * size / LOOKUP[b][1]
    b = LOOKUP[b][2]
    big = {"b": "B", "kb": "kB", "mb": "MB", "gb": "GB", "tb": "TB",
           "pb": "PB", "kib": "KiB", "mib": "MiB", "gib": "GiB",
           "tib": "TiB", "l": "L", "floz": "fl oz", "kwh": "kWh", "wh": "Wh",
           "j": "J", "kj": "kJ", "w": "W", "kw": "kW", "mw": "MW",
           "btu": "BTU", "pa": "Pa", "hpa": "hPa", "kpa": "kPa",
           "mmhg": "mmHg", "m2": "m\u00b2", "km2": "km\u00b2",
           "cm2": "cm\u00b2", "m3": "m\u00b3", "ml": "mL", "cl": "cL"}
    return f"{v:,.6g} {big.get(b, b)}"
