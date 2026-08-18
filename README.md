# Bluebikes Rebalancing Optimization

## Introduction

Bluebikes are a convenient way to get around Boston, but one common problem is arriving at a station only to find that there are no bikes available. This project asks a simple question: **can math help reduce that problem?**

Using July 2026 Bluebikes trip data, I analyzed bike flows during the **8–9 AM morning commute period**. Some stations experience more departures than arrivals and gradually lose bikes, while others gain more bikes than they lose. Given these imbalances, how can available bikes be redistributed efficiently?

I first created a **greedy baseline** that rebalances each deficit station using the nearest surplus stations with bikes available. I then modeled the same problem as a **minimum-cost maximum-flow optimization**, which considers the entire network simultaneously to determine how bikes should be redistributed while minimizing total bike-distance moved.

### The Question

**Given the average 8–9 AM flow across the Bluebikes network, can a network optimization model rebalance the same number of bikes more efficiently than a simple nearest-station strategy?**

The optimized model redistributed **335 bikes using 335.67 bike-km**, compared with **1,048.23 bike-km** for the greedy baseline — a **67.98% reduction in modeled repositioning distance**.

*Bike-km measures the total distance bikes are repositioned: moving 5 bikes 2 km contributes 10 bike-km.*

## Results

The optimization model redistributed the same 335 available bikes as the greedy baseline while substantially reducing total bike-distance traveled.

| Metric | Greedy Baseline | Min-Cost Max-Flow |
|---|---:|---:|
| Bikes Repositioned | 335 | 335 |
| Total Bike-km | 1,048.23 | 335.67 |
| Reduction in Bike-km | — | **67.98%** |

The optimized solution moved each bike approximately **1.00 km on average**, with a maximum transfer distance of **2.50 km**.

![Greedy vs. Optimized Rebalancing](outputs/greedy_vs_optimized.png)

## Methodology

### 1. Trip Data Processing

The July 2026 Bluebikes trip data CSV is loaded with pandas and stored in a SQLite database. Timestamps are converted to datetime format before the data is inserted into the database.

### 2. Station Flow Analysis

SQL is used to calculate average arrivals and departures for each station between **8:00 AM and 9:00 AM across all 31 days of July 2026**.

Average net flow is calculated as:

`average arrivals - average departures`

Stations with negative net flow are treated as stations with **rebalancing demand**, while stations with positive net flow provide **rebalancing supply**.

Because bikes are discrete, deficit values are rounded up and surplus values are rounded down to whole bikes.

### 3. Station Distances

Latitude and longitude data from the trip dataset are used to calculate distances between every surplus and deficit station using the Haversine formula.

These distances represent the cost associated with assigning bikes between station pairs.

### 4. Min-Cost Max-Flow Optimization

A mixed-integer optimization model is constructed using PuLP.

For each surplus station `i` and deficit station `j`, the model creates an integer decision variable:

`x[i,j] = number of bikes repositioned from station i to station j`

The model minimizes:

`Σ (bikes moved × station-to-station distance)`

subject to:

- A surplus station cannot provide more bikes than its available rebalancing supply.
- A deficit station cannot receive more bikes than its estimated rebalancing demand.
- The model redistributes all available rebalancing supply.

Because modeled rebalancing demand exceeds available supply, the model assigns all available surplus bikes while minimizing total bike-km.

### 5. Greedy Baseline

The optimized solution is compared against a simpler greedy heuristic.

For each deficit station, the greedy algorithm takes bikes from the nearest surplus station with available supply. If that station cannot completely satisfy the deficit, it continues to the next-nearest surplus station.

Unlike the optimization model, this method makes local decisions without considering their effect on the entire network.

The greedy strategy required **1,048.23 bike-km**, compared with **335.67 bike-km** for the optimized allocation.

This represents a **67.98% reduction in modeled repositioning distance**.

## Visualizations

### Largest Optimized Transfers

![Largest Optimized Transfers](outputs/top_optimized_transfers.png)

### Optimized Transfer Distance Distribution

![Optimized Transfer Distance Distribution](outputs/optimized_distance_distribution.png)

## Technologies

- Python
- SQL / SQLite
- pandas
- NumPy
- PuLP
- Matplotlib

## Project Structure

```text
bike-project/
├── src/
│   ├── load_database.py
│   └── rebalancing_optimization.py
├── notebooks/
│   └── exploration.ipynb
├── outputs/
│   ├── greedy_vs_optimized.png
│   ├── top_optimized_transfers.png
│   └── optimized_distance_distribution.png
├── README.md
├── requirements.txt
└── .gitignore
```

## Data

This project uses the **July 2026 Bluebikes trip dataset**.

The raw CSV is not included in this repository because it exceeds GitHub's file-size limit. The compressed July 2026 dataset can be downloaded from the [Bluebikes trip data archive](https://s3.amazonaws.com/hubway-data/index.html).

Download `202607-bluebikes-tripdata.zip`, extract the CSV, and place it at:

```text
data/202607-bluebikes-tripdata.csv
```

Then create the SQLite database:

```bash
python src/load_database.py
```

This generates:

```text
database/bikeshare.db
```

## Installation

Install the required Python packages:

```bash
pip install -r requirements.txt
```

Then run the optimization:

```bash
python src/rebalancing_optimization.py
```

## Limitations

This model estimates rebalancing needs using observed completed trips. The trip dataset does not directly observe customers who wanted a bike when a station was empty, customers who could not return a bike to a full station, or Bluebikes' internal rebalancing operations.

Additionally, geographic station-to-station distance is used as the optimization cost. The model therefore minimizes **bike-distance repositioned**, rather than the actual driving distance of rebalancing vehicles. A more advanced extension could formulate the problem as a vehicle-routing problem incorporating van capacity, road-network distances, and multiple rebalancing vehicles.