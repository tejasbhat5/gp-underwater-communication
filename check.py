from src.udc.gp import create_pset, gen_grow_typed, Float
from deap import gp
import random

pset = create_pset()
random.seed(12345)
max_depth = 4
num_trees = 50000
max_obs = 0
over_limit = 0
dist = {}

for _ in range(num_trees):
    t = gp.PrimitiveTree(gen_grow_typed(pset, 2, max_depth, Float))
    h = t.height
    max_obs = max(max_obs, h)
    dist[h] = dist.get(h, 0) + 1
    if h > max_depth: over_limit += 1

print('----------------------------------------')
print(f'Trees generated: {num_trees} (max_depth limit: {max_depth})')
print(f'Max height observed: {max_obs}')
print(f'Over limit: {over_limit}')
print('----------------------------------------')
print('Distribution:')
for h in sorted(dist.keys()):
    pct = (dist[h] / num_trees) * 100
    print(f'  Height {h}: {dist[h]:>6} trees ({pct:>5.2f}%)')
