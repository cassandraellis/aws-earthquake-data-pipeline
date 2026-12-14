CREATE TABLE IF NOT EXISTS events (
 occurred varchar(17) PRIMARY KEY,
 region varchar(160) NOT NULL CHECK(length(trim(region))>0),
 magnitude numeric(3,1) NOT NULL CHECK(magnitude BETWEEN 0 AND 10),
 latitude numeric(7,4) NOT NULL CHECK(latitude BETWEEN -90 AND 90),
 longitude numeric(7,4) NOT NULL CHECK(longitude BETWEEN -180 AND 180)
)
