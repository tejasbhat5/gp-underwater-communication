"""
Strongly Typed Genetic Programming — Minimal DEAP Demo
======================================================
This script demonstrates DEAP's PrimitiveSetTyped with two custom
types that have NO inheritance relationship:
  - Float : a numeric value
  - Flag  : a boolean-like value

Using custom types avoids Python's bool-is-a-subclass-of-int problem
and shows how STGP works with domain-specific types (like Depth,
Temperature, and Power in the UDC project).

It builds a type-safe tree, compiles it, evaluates it, and then
shows an invalid type combination that STGP would reject.
"""

import random
import operator
from functools import partial
from deap import gp


# ---------------------------------------------------------------------------
# 0. Define custom types (no inheritance relationship)
# ---------------------------------------------------------------------------
# In real STGP, types are Python classes.  Using simple empty classes
# ensures that Float and Flag are completely distinct — neither is a
# subclass of the other.  This is critical because Python's bool is a
# subclass of int, which breaks type separation.
class Float:
    """Represents a numeric value (like depth, temperature, power)."""
    pass


class Flag:
    """Represents a boolean-like decision value."""
    pass


# ---------------------------------------------------------------------------
# 1. Create a Typed Primitive Set
# ---------------------------------------------------------------------------
# PrimitiveSetTyped enforces type constraints on every terminal and primitive.
# The first argument is the name, the second is the input argument types, and
# the third is the return type.  Here: no inputs, root returns Float.
pset = gp.PrimitiveSetTyped("main", [], Float)

# ---------------------------------------------------------------------------
# 2. Typed Terminals (inputs=0, output type specified)
# ---------------------------------------------------------------------------
# These are leaf nodes.  Each has a fixed type that must match what the
# parent primitive expects.  We use functools.partial instead of lambda
# so DEAP can pickle the generating function (avoids RuntimeWarning).
pset.addEphemeralConstant("rf", partial(random.uniform, 0.0, 10.0), Float)
pset.addEphemeralConstant("rb", partial(random.choice, [True, False]), Flag)

# ---------------------------------------------------------------------------
# 3. Typed Primitives (inputs > 0, typed arguments + return type)
# ---------------------------------------------------------------------------
# Each primitive declares the types of its children AND its own return type.
# DEAP will never let you connect a Flag child to a Float input (or vice versa).

# Float, Float -> Float
pset.addPrimitive(operator.add, [Float, Float], Float, name="add")
pset.addPrimitive(operator.mul, [Float, Float], Float, name="mul")
pset.addPrimitive(operator.sub, [Float, Float], Float, name="sub")

# Flag, Flag -> Flag
pset.addPrimitive(operator.and_, [Flag, Flag], Flag, name="AND")
pset.addPrimitive(operator.or_,  [Flag, Flag], Flag, name="OR")

# Float, Float -> Flag  (bridges the two type worlds)
pset.addPrimitive(operator.gt, [Float, Float], Flag, name="GT")
pset.addPrimitive(operator.lt, [Float, Float], Flag, name="LT")

# Flag -> Float  (converts Flag back to Float so the root can be Float)
def flag_to_float(f):
    return 1.0 if f else 0.0

pset.addPrimitive(flag_to_float, [Flag], Float, name="toFloat")

# ---------------------------------------------------------------------------
# 4. Demonstrate type-aware primitive selection
# ---------------------------------------------------------------------------
# The key feature of PrimitiveSetTyped: you can query which primitives
# and terminals return a given type.  This is how STGP guides tree
# construction — at each node, you only pick from primitives/terminals
# whose return type matches what the parent expects.

print("=" * 60)
print("Type-Aware Primitive Selection")
print("=" * 60)
print(f"Primitives returning Float: {[p.name for p in pset.primitives[Float]]}")
print(f"Primitives returning Flag : {[p.name for p in pset.primitives[Flag]]}")
print(f"Terminals of type Float   : {[t.name for t in pset.terminals[Float]]}")
print(f"Terminals of type Flag    : {[t.name for t in pset.terminals[Flag]]}")
print()

# ---------------------------------------------------------------------------
# 5. Build a type-safe tree using genHalfAndHalf with a retry loop
# ---------------------------------------------------------------------------
# DEAP's genHalfAndHalf uses arity (not types) during construction, so some
# generated trees may be type-invalid.  We use a retry loop: generate, try
# to compile, and retry if compilation fails.  This is the standard DEAP
# pattern for STGP — the type system acts as a filter.

def generate_type_safe_tree(pset, min_depth=1, max_depth=3, max_attempts=500):
    """Generate a tree that passes STGP type checking."""
    for _ in range(max_attempts):
        expr = gp.genHalfAndHalf(pset, min_=min_depth, max_=max_depth)
        tree = gp.PrimitiveTree(expr)
        try:
            gp.compile(tree, pset)  # type-check: raises SyntaxError if invalid
            return tree
        except SyntaxError:
            continue
    raise RuntimeError(f"Could not generate type-safe tree in {max_attempts} attempts")

tree = generate_type_safe_tree(pset, min_depth=2, max_depth=3)

print("=" * 60)
print("Generated Type-Safe Tree")
print("=" * 60)
print(tree)
print()

# ---------------------------------------------------------------------------
# 6. Compilation
# ---------------------------------------------------------------------------
# compile() walks the tree and returns a callable Python function.
# Each primitive is replaced by its actual Python function (operator.add, etc.)
# and each terminal by its value.
#
# NOTE: When the pset has zero input arguments ([]), compile() evaluates the
# tree immediately and returns the raw result rather than a lambda.  This is
# by design — a tree with no free variables is a constant expression.
func = gp.compile(tree, pset)

print("Compiled result (raw value, since pset has no inputs):", func)
print()

# ---------------------------------------------------------------------------
# 7. Evaluation
# ---------------------------------------------------------------------------
# Since the pset has no input arguments, compile() already evaluated the tree.
# The result is the final value directly.
print("Evaluation result:", func)
print()

# ---------------------------------------------------------------------------
# 8. How STGP Prevents Invalid Type Combinations
# ---------------------------------------------------------------------------
# If you try to build a tree where, say, an 'add' node receives a Flag child,
# DEAP's compile() will raise a SyntaxError at compile time — not at
# evaluation time.  The type system catches the mistake before execution.
#
# DEAP's compile() generates a Python expression string from the tree and
# calls Python's built-in compile().  When types don't match, the generated
# string is syntactically invalid, producing a SyntaxError.  This is DEAP's
# type-checking mechanism for STGP.

print("=" * 60)
print("Demonstration: Invalid Tree Rejected by STGP")
print("=" * 60)

try:
    # Manually construct a tree: add(True_flag, 3.5)  -- Flag + Float is illegal
    # add expects [Float, Float], but rb returns Flag
    invalid_tree = gp.PrimitiveTree([
        pset.mapping["add"],          # root: add(Float, Float) -> Float
        pset.mapping["rb"],           # child 0: Flag  <-- WRONG TYPE!
        pset.mapping["rf"],           # child 1: Float
    ])
    # PrimitiveTree construction succeeds (no type checking at construction),
    # but compilation fails because the types don't match.
    result = gp.compile(invalid_tree, pset)
    print("This should NOT print — the tree is invalid.")
except SyntaxError as e:
    print(f"Rejected!  SyntaxError: {e}")
    print("DEAP tried to compile: add(Flag_value, Float_value)")
    print("But 'add' requires [Float, Float] — type mismatch caught at compile time!")

print()
print("=" * 60)
print("How This Relates to the Underwater Data Centre Project")
print("=" * 60)
print("""
In the UDC project, different physical quantities have different types:
  - depth (float, metres)
  - temperature (float, °C)
  - power (float, kW)
  - cooling_strategy (categorical / enum)

Without STGP, a GP system could generate nonsense like:
    add(depth, cooling_strategy)   # metres + "liquid_cooling" ???

With PrimitiveSetTyped, each quantity is a distinct type.  Primitives
declare which types they accept and return.  DEAP guarantees that every
generated tree is type-safe BEFORE evaluation, so you never waste time
evaluating physically impossible configurations.

The same pattern shown here — define types, terminals, and primitives —
scales directly to the UDC domain.  You simply replace 'int' and 'bool'
with 'Depth', 'Temperature', 'Power', etc.
""")