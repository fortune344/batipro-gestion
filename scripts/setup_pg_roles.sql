-- Script de création du rôle applicatif cloisonné (CDCT §4.2 Niveau 2)
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_service_user') THEN
    CREATE ROLE app_service_user LOGIN PASSWORD 'CHANGE_ME_APP_SERVICE_PASS';
  END IF;
END
$$;
REVOKE CREATE ON SCHEMA public FROM app_service_user;
GRANT USAGE ON SCHEMA public TO app_service_user;
