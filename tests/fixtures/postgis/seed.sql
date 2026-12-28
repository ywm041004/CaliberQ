INSERT INTO stat_zone (zone_id, geometry_version, geom)
VALUES (
    'zone-1',
    'geometry-v1',
    ST_GeomFromText(
        'POLYGON((120 30,120.02 30,120.02 30.02,120 30.02,120 30))',
        4490
    )
);

INSERT INTO scene (
    scene_id,
    scene_kind,
    acquired_on,
    cloud,
    off_nadir,
    quality_flags,
    product_level,
    geometry_version,
    geom
)
VALUES
    (
        'comm-valid',
        'comm',
        DATE '2026-03-01',
        10,
        5,
        ARRAY['good'],
        'L2',
        'geometry-v1',
        ST_GeomFromText(
            'POLYGON((120 30,120.01 30,120.01 30.01,120 30.01,120 30))',
            4490
        )
    ),
    (
        'pub-valid',
        'pub',
        DATE '2026-03-02',
        10,
        5,
        ARRAY['good'],
        'L2',
        'geometry-v1',
        ST_GeomFromText(
            'POLYGON((120 30,120.01 30,120.01 30.01,120 30.01,120 30))',
            4490
        )
    ),
    (
        'comm-cloud-80',
        'comm',
        DATE '2026-03-03',
        80,
        5,
        ARRAY['good'],
        'L2',
        'geometry-v1',
        ST_GeomFromText(
            'POLYGON((120 30,120.02 30,120.02 30.02,120 30.02,120 30))',
            4490
        )
    );
