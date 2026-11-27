# dynamic-games-simulator

[Български](README.bg.md)

A simple web-based simulator for creating and analysing dynamic resource allocation games, written in TypeScript. Inspired by the karma_game_library available on PyPI.

## Start the system

To run the server:

> node backend/server.js

User panel:

> open http://127.0.0.1:8000/

Admin panel:

> open http://127.0.0.1:8000/admin.html

## Running the simulation

Start the server as described above, open the admin panel, and click
**Generate data**. Allow multiple downloads if the browser asks for
permission. The generation runs in the browser and can take a long time,
especially for larger systems.

The `generate_all_data` function in [frontend/admin.html](frontend/admin.html)
orchestrates random data generation by calling
`generate_data(subzone, users)` for each configuration. It defines two sets:

| Users | Subzone indices | Spaces |
| --- | --- | --- |
| 100 | 9, 10, 11, 12 | 1, 4, 10, 20 |
| 10,000 | 13, 14, 15, 16 | 100, 400, 1,000, 2,000 |

Only the 100-user calls are enabled by default. Uncomment the four
10,000-user calls in `generate_all_data` to generate the larger set as well;
comment out the 100-user calls if only the larger set is needed.

For each configuration, `generate_data` currently performs 50 runs of 10,000
iterations. It downloads CSV files at iterations 10, 100, and every 1,000
iterations from 1,000 through 10,000. Each CSV row contains the users' karma
values for one run, and its filename identifies the number of spaces, users,
and iterations. This is separate from the admin panel's **Start** button,
which currently performs a sample allocation rather than this data-generation
workflow.

The parameters are currently changed in the source files, not in the panel.
Save the changes and reload the admin page before clicking **Generate data**
again. A few example scenarios:

#### Increase the number of users

In `generate_all_data`, add or replace a call, for example:

```js
await generate_data(13, 20000);
```

The first argument selects a zero-based subzone index; the second sets the
number of simulated users. This example uses the existing 100-space subzone.
Choose or add a subzone with an appropriate capacity as described below.
Larger user counts increase execution time and download size.

#### Change runs (iterations)

To perform more runs per configuration, change `const runs = 50` inside
`generate_data`, for example to `const runs = 100`. Each run produces a row
in each exported CSV.

Iterations are allocation rounds within a run. Although `generate_data` has an
`iterations` parameter, its call to `allocation.stress_random` currently
hard-codes `10000`. To run, for example, 12,000 iterations and export the
additional checkpoints:

1. In `generate_data` in [frontend/admin.html](frontend/admin.html), replace
   the hard-coded `10000` argument to `allocation.stress_random` with
   `iterations`, and call `generate_data(13, 10000, 12000)` from
   `generate_all_data`.
2. In [frontend/allocation.js](frontend/allocation.js), add `11000` and
   `12000` to the `output_at_iter` array in `stress_random`, so those karma
   snapshots are recorded.
3. In `generate_data`, change the upper bound of **both** loops over
   `analysis_array` from `10000` to `iterations`, so the new snapshots are
   collected and exported.

Keep the existing checkpoints through 10,000 when making this change: the
current export code reads those snapshots explicitly.

#### Change the spaces in a subzone

Edit the entry for the same zero-based subzone index in both
`spaces_per_subzone` arrays: the one in
[frontend/allocation.js](frontend/allocation.js) controls allocation, while the
copy in [frontend/admin.html](frontend/admin.html) is used for logging and CSV
filenames. For example, change index 13 from `100` to `150` in both arrays,
then run `generate_data(13, 10000)`. To add a new capacity instead, append the
same value to both arrays and use its new index in `generate_all_data`.

## Reservation process details

Priority to points equivalence:
   - low = 2 pt.
   - medium = 5 pt.
   - high = 10 pt.

Algorithm for allocating the spaces:

 - each user places a vector of bids for each subzone
 - for each subzone with `M` spaces, the system executes the following allocation procedure:
   - allocate spaces to the users with "high" bids;
     let's denote their number by `U_h`.
   - if `M >= U_h` (i.e. there are still spaces to
     allocate), allocate as much as possible, spaces to the users with  "medium" bids; let's denote their number by `U_m`.
   - if `M >= U_h + U_m` (i.e. there are still spaces to allocate), allocate as much as possible, spaces to the users with "low" bids; let's denote their number by `U_l`.
 - if at any point 2 users compete with the same bid for a given space, the one with the smaller (earlier) timestamp wins.
