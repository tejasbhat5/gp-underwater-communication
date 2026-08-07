"""
Strongly Typed GP — Standalone DEAP Example
===========================================
Uses PrimitiveSetTyped with two custom types (Float, Flag).
Generates a tree, compiles it, evaluates it with sample inputs,
and demonstrates rejection of an invalid type combination.
"""

import random
import operator
from functools import partial
from deap import gp

# ---------------------------------------------------------------------------
# Custom types (no inheritance relationship — avoids bool-is-int problem)
# ---------------------------------------------------------------------------
class Float:
    pass

class Flag:
    pass

# ---------------------------------------------------------------------------
# 1. Create the PrimitiveSetTyped
# ---------------------------------------------------------------------------
# Inputs: two Float arguments named "x" and "y".  Root returns Float.
pset = gp.PrimitiveSetTyped("main", [Float, Float], Float)
pset.renameArguments(**{"ARG0": "x", "ARG1": "y"})

print("[1] Created PrimitiveSetTyped('main', [Float, Float], Float)")
print(f"    Input arguments: x (Float), y (Float)")
print(f"    Root return type: Float")
print()

# ---------------------------------------------------------------------------
# 2. Add typed terminals
# ---------------------------------------------------------------------------
pset.addEphemeralConstant("rf", partial(random.uniform, 0.0, 10.0), Float)
pset.addEphemeralConstant("rb", partial(random.choice, [True, False]), Flag)

print("[2] Added typed terminals:")
print(f"    rf  -> Float  (random float 0..10)")
print(f"    rb  -> Flag   (random True/False)")
print()

# ---------------------------------------------------------------------------
# 3. Add typed primitives
# ---------------------------------------------------------------------------
pset.addPrimitive(operator.add, [Float, Float], Float, name="add")
pset.addPrimitive(operator.mul, [Float, Float], Float, name="mul")
pset.addPrimitive(operator.sub, [Float, Float], Float, name="sub")
pset.addPrimitive(operator.and_, [Flag, Flag], Flag, name="AND")
pset.addPrimitive(operator.or_,  [Flag, Flag], Flag, name="OR")
pset.addPrimitive(operator.gt, [Float, Float], Flag, name="GT")
pset.addPrimitive(operator.lt, [Float, Float], Flag, name="LT")

def flag_to_float(f):
    return 1.0 if f else 0.0

pset.addPrimitive(flag_to_float, [Flag], Float, name="toFloat")

print("[3] Added typed primitives:")
print(f"    add, mul, sub  : (Float, Float) -> Float")
print(f"    AND, OR        : (Flag, Flag)   -> Flag")
print(f"    GT, LT         : (Float, Float) -> Flag")
print(f"    toFloat        : (Flag)         -> Float")
print()

# ---------------------------------------------------------------------------
# 4. Generate a type-safe individual
# ---------------------------------------------------------------------------
print("[4] Generating a type-safe individual...")

def generate_type_safe(pset, min_d=2, max_d=3, attempts=500):
    for _ in range(attempts):
        expr = gp.genHalfAndHalf(pset, min_=min_d, max_=max_d)
        tree = gp.PrimitiveTree(expr)
        try:
            gp.compile(tree, pset)
            return tree
        except SyntaxError:
            continue
    raise RuntimeError("Failed to generate type-safe tree")

tree = generate_type_safe(pset)
print(f"    Generated tree: {tree}")
print()

# ---------------------------------------------------------------------------
# 5. Compile the tree
# ---------------------------------------------------------------------------
print("[5] Compiling the tree...")
func = gp.compile(tree, pset)
print(f"    Compiled to: {func}")
print()

# ---------------------------------------------------------------------------
# 6. Evaluate with sample inputs
# ---------------------------------------------------------------------------
print("[6] Evaluating with sample inputs:")
test_inputs = [(1.0, 2.0), (5.0, 3.0), (7.0, 7.0)]
for a, b in test_inputs:
    result = func(a, b)
    print(f"    f({a}, {b}) = {result}")
print()

# ---------------------------------------------------------------------------
# 7. Demonstrate invalid type combination
# ---------------------------------------------------------------------------
print("[7] Demonstrating invalid type combination...")
try:
    invalid_tree = gp.PrimitiveTree([
        pset.mapping["add"],   # expects [Float, Float]
        pset.mapping["rb"],    # returns Flag — WRONG!
        pset.mapping["rf"],    # returns Float
    ])
    gp.compile(invalid_tree, pset)
    print("    (should not reach here)")
except SyntaxError as e:
    print(f"    Caught SyntaxError: {e}")
    print("    Reason: 'add' expects (Float, Float) but got (Flag, Float)")
    print("    STGP rejected this tree at compile time.")