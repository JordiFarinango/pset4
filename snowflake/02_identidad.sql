-- Ejecutar únicamente en la cuenta académica aprobada y con el rol de seguridad que corresponda.
-- Ejecutar después de PSET4_BOOTSTRAP_OK con la clave pública en lugar de la plantilla.
USE ROLE SECURITYADMIN;
EXECUTE IMMEDIATE $$
DECLARE
    wrong_account EXCEPTION (-20001, 'Seleccione la cuenta académica autorizada');
BEGIN
    IF ($PSET4_ACCOUNT_LOCATOR IS NULL OR CURRENT_ACCOUNT() <> $PSET4_ACCOUNT_LOCATOR
        OR $PSET4_ACCOUNT_IDENTIFIER IS NULL
        OR CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME() <> $PSET4_ACCOUNT_IDENTIFIER) THEN
        RAISE wrong_account;
    END IF;
    CREATE USER PSET4_ETL_USER TYPE = SERVICE
        RSA_PUBLIC_KEY = '<BASE64_DE_LA_CLAVE_PUBLICA_SIN_CABECERAS>'
        DEFAULT_ROLE = PSET4_ETL_ROLE DEFAULT_SECONDARY_ROLES = ()
        DEFAULT_WAREHOUSE = PSET4_ETL_WH COMMENT = 'PSet4: ejecución sintética';
    GRANT ROLE PSET4_ETL_ROLE TO USER PSET4_ETL_USER;
    RETURN 'PSET4_IDENTIDAD_OK';
END;
$$;
