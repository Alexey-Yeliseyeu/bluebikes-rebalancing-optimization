import pandas as pd
import sqlite3

df = pd.read_csv("data/202607-bluebikes-tripdata.csv")

df["started_at"] = pd.to_datetime(df["started_at"])
df["ended_at"] = pd.to_datetime(df["ended_at"])
#converting to datetime before creating sql database

conn = sqlite3.connect("database/bikeshare.db")
#connection and where databse going

df.to_sql(
    "trips",
    conn,
    if_exists="replace",
    index=False
) 
conn.close() 