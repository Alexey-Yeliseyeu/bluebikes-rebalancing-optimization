import sqlite3
import pandas as pd
import numpy as np

#for the distance between stations calculations
from math import radians, sin, cos, sqrt, atan2

#for optimization
import pulp

#for visualization
import matplotlib.pyplot as plt

conn = sqlite3.connect("database/bikeshare.db")
#query extracts the average flow of each station for 8-9am
query = """
WITH departures AS (
    SELECT
        start_station_name AS station,
        strftime('%H', started_at) AS hour,
        COUNT(*) / 31.0 AS avg_departures
    FROM trips
    WHERE start_station_name IS NOT NULL
    GROUP BY station, hour
),

arrivals AS (
    SELECT
        end_station_name AS station,
        strftime('%H', ended_at) AS hour,
        COUNT(*) / 31.0 AS avg_arrivals
    FROM trips
    WHERE end_station_name IS NOT NULL
    GROUP BY station, hour
)

SELECT
    d.station,
    d.hour,
    ROUND(d.avg_departures, 2) AS avg_departures,
    ROUND(COALESCE(a.avg_arrivals, 0), 2) AS avg_arrivals,
    ROUND(COALESCE(a.avg_arrivals, 0) - d.avg_departures, 2) AS avg_net_flow
FROM departures d
LEFT JOIN arrivals a
    ON d.station = a.station
    AND d.hour = a.hour
WHERE d.hour = '08'
ORDER BY d.station, d.hour;
"""

df = pd.read_sql_query(query, conn)

conn.close()


deficit_stations = df[df["avg_net_flow"] < 0].copy()
surplus_stations = df[df["avg_net_flow"] > 0].copy()

# Stations that lose bikes have rebalancing demand
deficit_stations["rebalancing_demand"] = np.ceil(-deficit_stations["avg_net_flow"]).astype(int)

# Stations that gain bikes provide rebalancing supply, rounded down for safety because 3.68 bike gain is only 3. 
surplus_stations["rebalancing_supply"] = np.floor(surplus_stations["avg_net_flow"]).astype(int)

# Remove stations that have less than 1 whole bike available
surplus_stations = surplus_stations[surplus_stations["rebalancing_supply"] > 0].copy()


conn = sqlite3.connect("database/bikeshare.db")
#avg done to account for slight variations in lat/long while even DISTINCT may repeat instances
coords_query = """
SELECT
    start_station_name AS station,
    AVG(start_lat) AS lat,
    AVG(start_lng) AS lng
FROM trips
WHERE start_station_name IS NOT NULL
GROUP BY start_station_name;
"""

station_coords = pd.read_sql_query(coords_query, conn)

conn.close()

#merging coordinates into defecit_stations and surplus_stations dataframes
deficit_stations = deficit_stations.merge(
    station_coords,
    on="station",
    how="left"
)

surplus_stations = surplus_stations.merge(
    station_coords,
    on="station",
    how="left"
)


#haversine function takes in lattitude and longitude of 2 points, and calculates distance between them. This is the one used for world because surface is round.
def haversine(lat1, lng1, lat2, lng2):
    R = 6371

    lat1 = radians(lat1)
    lng1 = radians(lng1)
    lat2 = radians(lat2)
    lng2 = radians(lng2)

    dlat = lat2 - lat1
    dlng = lng2 - lng1

    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlng / 2) ** 2
    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return R * c


#nested for loop comparing surplus station to every defecit station, and calculating the distance between them.
distance_rows = []
for _, surplus in surplus_stations.iterrows():
    for _, deficit in deficit_stations.iterrows():

        distance = haversine(
            surplus["lat"],
            surplus["lng"],
            deficit["lat"],
            deficit["lng"]
        )

        distance_rows.append({
            "from_station": surplus["station"],
            "to_station": deficit["station"],
            "distance_km": distance
        })
#converts list of dictionaries into dataframe
distances = pd.DataFrame(distance_rows)


#optimization problem 
#this is is a combination of ford-fulkerson(max flow) and
# min flow. Together, this is min-cost max-flow because maximizing 
# number of bikes moved from surplus stations to defecit stations while minimizing total km moved.
model = pulp.LpProblem(
    "Bluebikes_Rebalancing", #label name
    pulp.LpMinimize 
)


x = {} #creating empty dictionary to store decision vars
for _, surplus in surplus_stations.iterrows(): #loop thru surplus
    for _, deficit in deficit_stations.iterrows(): #loop thru every defecit station

        key = (surplus["station"], deficit["station"]) #creating dictionary key with 2 stations

        x[key] = pulp.LpVariable( #creates optimization variable
            f"x_{surplus['station']}_{deficit['station']}",
            lowBound=0, #means u cant move negative num of bikes
            cat="Integer" #can only move integer amounts of bikes
        )


# constraint that you cannot send out more bikes than surplus station has available for rebalancing
for _, surplus in surplus_stations.iterrows():

    station = surplus["station"]
    supply = surplus["rebalancing_supply"]

    model += (
        pulp.lpSum(
            x[(station, deficit["station"])]
            for _, deficit in deficit_stations.iterrows()
        )
        <= supply
    )


#constraint to not send a station more bikes than its rebalancing demand
for _, deficit in deficit_stations.iterrows():

    station = deficit["station"]
    demand = deficit["rebalancing_demand"]

    model += (
        pulp.lpSum(
            x[(surplus["station"], station)]
            for _, surplus in surplus_stations.iterrows()
        )
        <= demand
    )


# forces model to move all rebalancing supply, prevents moving 0 bikes
total_supply = surplus_stations["rebalancing_supply"].sum()
model += (
    pulp.lpSum(x.values()) == total_supply
)

#converting dataframe into dictionary for pulp
distance_lookup = {
    (row["from_station"], row["to_station"]): row["distance_km"]
    for _, row in distances.iterrows()
}

#objective function
#minimize num of bikes moved on route * distance of route
#not taking in van capacity into account
#flaw because treating bringing more bikes as more transportation cost even though van can fit multiple
#to account for this, would be a vehicle routing problem
#total bike-km = sum of (bikes moved * distance)
model += pulp.lpSum(
    x[key] * distance_lookup[key]
    for key in x
)


model.solve()


#putting solution into dataframe for good viewing 
solution_rows = []

for key, variable in x.items():
    if variable.value() > 0:
        solution_rows.append({
            "from_station": key[0],
            "to_station": key[1],
            "bikes_moved": int(variable.value()),
            "distance_km": distance_lookup[key]
        })

solution = pd.DataFrame(solution_rows)



solution["bike_km"] = (
    solution["bikes_moved"] * solution["distance_km"]
)
# print("Routes used:", len(solution))
# print("Total bikes moved:", solution["bikes_moved"].sum())
# print("Total bike-km:", round(solution["bike_km"].sum(), 2))
avg_distance_per_bike = (
    solution["bike_km"].sum()
    / solution["bikes_moved"].sum()
)
# print("Average distance per bike:", round(avg_distance_per_bike, 2))
# print("Longest route:", round(solution["distance_km"].max(), 2))




solution = solution.sort_values(
    "bikes_moved",
    ascending=False
)
print(solution.head(20).to_string(index=False))



#####################################
#nearest surplus greedy baseline
#for each deficit station, take bikes from the nearest surplus station first.If that surplus runs out, take from the next-nearest surplus station, and continue until either the deficit is filled or all supply is used.
#this algorithm makes desicions locally, not globally as opposed to the min-cost max-flow


#make copies so the original supply/demand data is not changed

greedy_supply = surplus_stations[["station", "rebalancing_supply"]].copy()
greedy_demand = deficit_stations[["station", "rebalancing_demand"]].copy()


greedy_rows = []
for _, deficit in greedy_demand.iterrows():

    deficit_station = deficit["station"]
    remaining_demand = deficit["rebalancing_demand"]

    #find surplus stations closest to this deficit station
    nearby_surpluses = distances[distances["to_station"] == deficit_station].sort_values("distance_km")

    #take bikes from the closest surplus stations first
    for _, route in nearby_surpluses.iterrows():

        if remaining_demand <= 0:
            break

        surplus_station = route["from_station"]

        available = greedy_supply.loc[greedy_supply["station"] == surplus_station,"rebalancing_supply"].iloc[0]

        if available <= 0:
            continue

        bikes_moved = min(available, remaining_demand)

        greedy_rows.append({
            "from_station": surplus_station,
            "to_station": deficit_station,
            "bikes_moved": int(bikes_moved),
            "distance_km": route["distance_km"]
        })

        #reduce remaining supply at the surplus station
        greedy_supply.loc[greedy_supply["station"] == surplus_station,"rebalancing_supply"] -= bikes_moved

        remaining_demand -= bikes_moved


greedy_solution = pd.DataFrame(greedy_rows)

#calculate bike-km for each transfer
greedy_solution["bike_km"] = (greedy_solution["bikes_moved"]* greedy_solution["distance_km"])

#compare greedy baseline against optimization
greedy_bike_km = greedy_solution["bike_km"].sum()
optimized_bike_km = solution["bike_km"].sum()

improvement = ((greedy_bike_km - optimized_bike_km)/ greedy_bike_km) * 100


# print("Greedy bikes moved:", greedy_solution["bikes_moved"].sum())
# print("Optimized bikes moved:", solution["bikes_moved"].sum())

# print("Greedy total bike-km:", round(greedy_bike_km, 2))
# print("Optimized total bike-km:", round(optimized_bike_km, 2))

# print("Optimization improvement:", round(improvement, 2), "%")








#summary calculations

optimized_bike_km = solution["bike_km"].sum()
greedy_bike_km = greedy_solution["bike_km"].sum()

optimized_bikes = solution["bikes_moved"].sum()
greedy_bikes = greedy_solution["bikes_moved"].sum()

avg_distance_per_bike = optimized_bike_km / optimized_bikes

improvement = (
    (greedy_bike_km - optimized_bike_km)
    / greedy_bike_km
) * 100


print("Optimized bikes moved:", optimized_bikes)
print("Greedy bikes moved:", greedy_bikes)
print("Optimized total bike-km:", round(optimized_bike_km, 2))
print("Greedy total bike-km:", round(greedy_bike_km, 2))
print("Average optimized distance per bike:", round(avg_distance_per_bike, 2), "km")
print("Optimization improvement:", round(improvement, 2), "%")
print("Longest optimized route:", round(solution["distance_km"].max(), 2), "km")


#visual 1, Greedy vs optimized total bike-km


methods = ["Greedy Baseline", "Min-Cost Flow"]
bike_km_values = [greedy_bike_km, optimized_bike_km]

plt.figure()

plt.bar(methods, bike_km_values)

plt.ylabel("Total Bike-km")
plt.title("Bluebikes Rebalancing Cost: Greedy vs Optimized")

plt.tight_layout()

plt.savefig(
    "outputs/greedy_vs_optimized.png",
    dpi=300
)

plt.show()


#visual 2, largest optimized bike transfers


top_transfers = (
    solution
    .sort_values("bikes_moved", ascending=False)
    .head(15)
    .copy()
)

top_transfers["route"] = (
    top_transfers["from_station"]
    + " → "
    + top_transfers["to_station"]
)

plt.figure(figsize=(11, 8))

plt.barh(
    top_transfers["route"],
    top_transfers["bikes_moved"]
)

plt.xlabel("Bikes Moved")
plt.title("Largest Optimized Bluebikes Rebalancing Transfers")

plt.gca().invert_yaxis()

plt.tight_layout()

plt.savefig(
    "outputs/top_optimized_transfers.png",
    dpi=300,
    bbox_inches="tight"
)

plt.show()




#visual 3, distribution of optimized transfer distances
plt.figure()

plt.hist(
    solution["distance_km"],
    bins=20
)

plt.xlabel("Transfer Distance (km)")
plt.ylabel("Number of Routes")
plt.title("Distribution of Optimized Rebalancing Distances")

plt.tight_layout()

plt.savefig(
    "outputs/optimized_distance_distribution.png",
    dpi=300
)

plt.show()


