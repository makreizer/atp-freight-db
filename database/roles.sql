DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atp_admin') THEN
        CREATE ROLE atp_admin NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atp_dispatcher') THEN
        CREATE ROLE atp_dispatcher NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atp_mechanic') THEN
        CREATE ROLE atp_mechanic NOLOGIN;
    END IF;
END
$$;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO atp_admin, atp_dispatcher, atp_mechanic;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO atp_admin;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO atp_admin;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    clients,
    transport_requests,
    cargos,
    tariffs,
    routes,
    route_points,
    trips,
    waybills
TO atp_dispatcher;

GRANT SELECT ON
    vehicle_models,
    vehicles,
    drivers,
    license_categories,
    driver_categories,
    maintenance,
    fuelings
TO atp_dispatcher;

GRANT USAGE, SELECT ON SEQUENCE
    clients_id_seq,
    transport_requests_id_seq,
    cargos_id_seq,
    tariffs_id_seq,
    routes_id_seq,
    route_points_id_seq,
    trips_id_seq,
    waybills_id_seq
TO atp_dispatcher;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    vehicle_models,
    vehicles,
    maintenance,
    fuelings
TO atp_mechanic;

GRANT SELECT ON
    drivers,
    license_categories,
    driver_categories,
    trips,
    waybills,
    routes
TO atp_mechanic;

GRANT USAGE, SELECT ON SEQUENCE
    vehicle_models_id_seq,
    vehicles_id_seq,
    maintenance_id_seq,
    fuelings_id_seq
TO atp_mechanic;
