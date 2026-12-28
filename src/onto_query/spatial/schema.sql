CREATE TABLE stat_zone (
    zone_id text PRIMARY KEY,
    geometry_version text NOT NULL,
    geom geometry(Polygon, 4490) NOT NULL
);

CREATE TABLE scene (
    scene_id text PRIMARY KEY,
    scene_kind text NOT NULL CHECK (scene_kind IN ('comm', 'pub')),
    acquired_on date NOT NULL,
    cloud numeric NOT NULL,
    off_nadir numeric NOT NULL,
    quality_flags text[] NOT NULL,
    product_level text NOT NULL,
    geometry_version text NOT NULL,
    geom geometry(Geometry, 4490) NOT NULL
);

CREATE TABLE coverage_snapshot (
    snapshot_id text PRIMARY KEY,
    spec_version text NOT NULL,
    geometry_version text NOT NULL,
    as_of date NOT NULL,
    grid_size_m numeric NOT NULL,
    comm_area_km2 double precision NOT NULL,
    pub_area_km2 double precision NOT NULL,
    total_area_km2 double precision NOT NULL,
    overlap_area_km2 double precision NOT NULL,
    geom geometry(Geometry, 4490)
);
