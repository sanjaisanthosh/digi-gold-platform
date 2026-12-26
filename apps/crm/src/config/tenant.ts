/**
 * Environment and tenant configuration for this CRM instance.
 *
 * One build can serve a single configured client (via VITE_TENANT_SLUG) or derive the
 * tenant slug from the first label of the hostname (sri-gold.crm.example.com -> "sri-gold").
 */
export {
  API_BASE_URL,
  API_ORIGIN,
  APP_ENV,
  IS_LOCAL,
  IS_PROD,
  IS_QA,
  TENANT_SLUG,
  resolveAssetUrl,
  type AppEnv,
} from './env.ts'
