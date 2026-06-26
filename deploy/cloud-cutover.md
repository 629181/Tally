Cloud Cutover Steps

1. Import Backend/schema.sql into Hostinger phpMyAdmin.
2. In Hostinger environment variables, set:
   DB_HOST
   DB_PORT
   DB_NAME
   DB_USER
   DB_PASSWORD
   JWT_SECRET
   IMPORT_SECRET
3. Deploy the Backend project and verify GET /health returns ok.
4. Run the importer against your current SQLite database:
   python deploy/migrate_sqlite_to_cloud.py --sqlite-db "C:/OSFollowUpSuiteShared/data/payment_followup.db" --api-base-url "https://your-domain/tally-api" --import-secret "your-import-secret"
5. Verify a few records in Hostinger phpMyAdmin:
   users
   tasks
   followups
   followup_history
6. Only after the import succeeds, set api_base_url in:
   Tally/config/runtime_config.json
   Tally/dist/OS Follow-Up Admin/_internal/config/runtime_config.json
   Tally/dist/OS Follow-Up Suite/_internal/config/runtime_config.json if present
7. Roll out the updated desktop build.
8. Keep the old SQLite file for rollback until cloud usage is verified.

Safety note
- The desktop app now falls back to local SQLite if api_base_url is set but the cloud API is unreachable.
- Do not delete the old SQLite database until login, tasks, followups, and notifications are verified in production.
