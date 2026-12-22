# leasecache

[![tests](https://github.com/solomonriaz/leasecache/actions/workflows/tests.yml/badge.svg)](https://github.com/solomonriaz/leasecache/actions/workflows/tests.yml)

Checks a cache in front of a database in every possible order of events. The usual recipe sounds safe: look into the cache first, and delete the entry when you write. This program finds the shortest story in which an old value ends up in the cache and stays there forever. One reader, one writer and five steps are enough. Then it shows which rules prevent that.

```python
from leasecache import Rules, World, check

world = World(away=False, crashes=False, writers=1, readers=1)
found, situations = check(Rules(lease=False, log=False), world)
print(situations, "situations")
print(*found["old value forever"].story, sep="\n")
```

```
21 situations
reader 1 finds nothing and turns to the main database
reader 1 reads version 0 there
writer 1 changes the main database to version 1
writer 1 deletes the entry in the cache
reader 1 puts version 0 into the cache
```

## Inspired by Meta

[Scaling Memcache at Facebook](https://www.usenix.org/conference/nsdi13/technical-sessions/presentation/nishtala) (Nishtala et al., 2013) describes how Facebook kept a very large cache in step with its databases. The rules in it look small, and each one is there because something went wrong without it. I wanted to see those stories for myself, so I built a program that finds them.

This is an independent project. It is not affiliated with Meta. The rules come from the paper, and the model of them is mine.

## The rules

- **Lease.** Whoever finds nothing in the cache gets a ticket. Every delete makes the ticket invalid, and without a valid ticket nobody may fill the cache.
- **Log.** The writer deletes the entry, and so does a program that follows the log of the database. If a writer dies halfway, the entry is still deleted.
- **Marker.** A second region has its own copy of the database, which lags behind. A writer there leaves a marker in the cache first. While the marker is there, readers go to the main database.

`check` goes through all orders of events for two writers, two readers and one key, the short ones first. So the first story it finds is a shortest one.

## Results

From `results.json`, written by `python benchmark.py`. How many steps does it take until an old value is in the cache and nothing is left that would ever remove it?

| Rules | One region | One region, writers may die | Second region | Second region, writers may die |
| --- | --- | --- | --- | --- |
| none | 10 steps | 8 steps | 12 steps | 10 steps |
| log | 12 steps | 10 steps | 14 steps | 12 steps |
| lease | never | 8 steps | 12 steps | 10 steps |
| lease and log | never | never | never | never |

Each rule stops one kind of accident, and you need both.

In the second region there is one more problem. You write something, look at it, and see the old value, because the copy has not caught up. With lease and log, that takes this many steps:

| Marker | Second region | Second region, writers may die |
| --- | --- | --- |
| none | 5 steps | 5 steps |
| a flag, as in the paper | 10 steps | 10 steps |
| a counter | never | never |

The paper says that its marker has this hole: if two people change the same key at once, one of them may remove the marker that the other still needs. The shortest story for that has 10 steps. The counter is my own idea. Every writer adds one, and every arrival takes one away. The search goes through 58,303 situations with it and finds nothing. It would break if the cache threw the counter away to make room, and the model does not include that.

Leases also help when many people want the same thing at once. Here 1,000 readers per second ask for one key, someone changes it about once per second, and the database takes 50 ms per answer. This is a simulation of one minute.

|  | Questions to the database | Most at once | Average wait | Old answers |
| --- | --- | --- | --- | --- |
| no rule | 3,293 | 68 | 2.74 ms | 2.4% |
| lease | 66 | 1 | 1.74 ms | 0% |
| lease, others take the old value | 66 | 1 | 0.05 ms | 5.5% |

## Run it

```
git clone https://github.com/solomonriaz/leasecache
cd leasecache
pip install -e ".[dev]"
pytest
python benchmark.py
```

## Limitations

- "Never" means never with two writers, two readers and one key. Bigger worlds are not checked.
- The cache in the model never forgets anything by itself and never fails.
- In the paper, a lease is only given out once every ten seconds per key. Here a new one can always be given out, which allows more orders of events.

## License

MIT, for the code in this repository.
