#pragma once
/* Product policy is selected at build time, never from downloaded metadata. */
#ifdef UPDATE_PRODUCT_POLICY_HEADER
#include UPDATE_PRODUCT_POLICY_HEADER
#else
namespace WatchUpdate {
#ifdef UPDATE_PRODUCT_X4
/* These strings are compared to cohort identity, not followed as redirects. */
constexpr const char *Repository="michaelrolphone-cmyk/RiscRTE-XTEINK-X4-PRO";
constexpr const char *Product="xteink-x4-pro";
constexpr const char *AssetPrefix="xteink-x4-pro";
constexpr bool RequireProduct=true,AllowRuntimeOnly=false;
/* No X4 release feed is published. An owner must explicitly configure one. */
#ifndef UPDATE_CATALOG_URL
#define UPDATE_CATALOG_URL ""
#endif
constexpr const char *CatalogUrl=UPDATE_CATALOG_URL;
#else
constexpr const char *Repository="michaelrolphone-cmyk/RiscRTE-T-Watch-S3";
constexpr const char *Product="twatch-s3";
constexpr const char *AssetPrefix="twatch-s3";
constexpr bool RequireProduct=false,AllowRuntimeOnly=true;
constexpr const char *CatalogUrl="https://raw.githubusercontent.com/michaelrolphone-cmyk/RiscRTE-T-Watch-S3/release-index/release-index.json";
#endif
}

#endif // externally selected provider policy
