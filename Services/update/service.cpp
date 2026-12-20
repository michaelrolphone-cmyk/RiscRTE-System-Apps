/* Ordinary, action-separated product services. Native providers own transport
 * and atomic admission. No radio, partition path, boot grants or driver writes. */
#include "RiscProviderV2.h"
#include "RiscHttpClientV1.h"
#include "RiscBankStoreV1.h"
#include "RiscPlatformClockV1.h"
#include "SoftwareUpdateV1.h"
#include "Catalog.h"
#ifndef UPDATE_SOURCE_ROUTES
#define UPDATE_SOURCE_ROUTES 0
#endif
#if UPDATE_SOURCE_ROUTES
#include "SourceRoutes.h"
#endif

#include <cstring>
#include <cstring>
/* Existing pinned freestanding helper, no libgcc-wide import expansion. */
extern "C" {
#include "../../lib/NativeApps/src/UnsignedDivisionCompat.c"
}
#ifndef UPDATE_FIRMWARE
#error "Compile explicitly with UPDATE_FIRMWARE=0 or 1"
#endif
namespace {
const risc_http_client_v1 *http;
const risc_bank_store_v1 *bank;
const risc_platform_clock_api_v1 *clock_api;
/* Fixed .bss belongs to this provider ELF. The required native loader places
 * its complete data image in PSRAM without an internal-RAM fallback. */
WatchUpdate::Catalog catalog_storage{};
char json_storage[WatchUpdate::CatalogMax];
char installed_manifest[RISC_BANK_MANIFEST_MAX];
WatchUpdate::Catalog *catalog;
char *json;
static_assert(sizeof(catalog_storage)+sizeof(json_storage)+sizeof(installed_manifest)<704u*1024u,"bounded PSRAM workspace");
uint32_t json_size,selected;
uint64_t http_handle,bank_handle,utc,deadline;
software_update_status_v1 view;
bool started,in_call;
#if UPDATE_SOURCE_ROUTES
static_assert(UPDATE_FIRMWARE==1,"Source routes belong only to the firmware provider");
WatchUpdate::Routes::Source selected_source{};
bool source_routed=false;
#endif
uint8_t chunk[RISC_HTTP_CHUNK_MAX];
int32_t last_error;
bool cleanup() {
 if(http_handle){int s=http->close(http->context,http_handle);if(s!=RISC_HTTP_OK)return false;http_handle=0;}
 if(bank_handle){if((view.state==SOFTWARE_UPDATE_ACTIVATED||view.state==SOFTWARE_UPDATE_ACTIVATION_UNKNOWN))return false;int s=bank->abort(bank->context,bank_handle);if(s!=RISC_BANK_OK)return false;bank_handle=0;}
 return true;
}
bool fail(int32_t error) {
 last_error=error;view.error=error;
 view.state=cleanup()?SOFTWARE_UPDATE_ERROR:SOFTWARE_UPDATE_RETAINED;return false;
}
bool budget(void*) {clock_api->sleep_ms(clock_api->context,1);return clock_api->monotonic_ms(clock_api->context)<deadline;}
bool open(const char *url,uint32_t bytes) {
 risc_http_request_v1 r={sizeof(r),url,bytes,300000,utc};
 int32_t e=http->open(http->context,&r,&http_handle);
 if(e!=RISC_HTTP_OK)return fail(e);return true;
}
bool cohortSupported() {
 /* Read no optional pointer until its full appended field is present. */
 return bank->struct_size>=offsetof(risc_bank_store_v1,cohort_status)+sizeof(bank->cohort_status)&&
  bank->struct_size>=offsetof(risc_bank_store_v1,begin_cohort)+sizeof(bank->begin_cohort)&&
  bank->cohort_status&&bank->begin_cohort;
}
template<size_t N> bool terminated(const char (&s)[N]) {
 for(size_t i=0;i<N;++i)if(!s[i])return true;return false;
}
bool installedProductMatches() {
 if(!WatchUpdate::RequireProduct)return true;
 if(!cohortSupported())return false;
 risc_bank_cohort_status_v1 have={};have.struct_size=sizeof(have);
 return bank->cohort_status(bank->context,&have)==RISC_BANK_OK&&
  terminated(have.product)&&terminated(have.version)&&terminated(have.source_repo)&&terminated(have.source_revision)&&
  !std::strcmp(have.product,WatchUpdate::Product)&&!std::strcmp(have.source_repo,WatchUpdate::Repository)&&
  WatchUpdate::revision(have.source_revision)&&WatchUpdate::version(have.version);
}
#if UPDATE_SOURCE_ROUTES
bool readSource(const risc_bank_status_v1& status,WatchUpdate::Routes::Source& out) {
 if(!cohortSupported()||!terminated(status.layout)||!terminated(status.runtime_version))return false;
 risc_bank_cohort_status_v1 have={};have.struct_size=sizeof(have);
 if(bank->cohort_status(bank->context,&have)!=RISC_BANK_OK||!terminated(have.product)||!terminated(have.version)||
    !terminated(have.source_repo)||!terminated(have.source_revision))return false;
 static_assert(sizeof(out.product)==sizeof(have.product),"Source product bounds must match the native ABI");
 out={};std::strcpy(out.product,have.product);std::strcpy(out.version,have.version);
 std::strcpy(out.source_repo,have.source_repo);std::strcpy(out.source_revision,have.source_revision);
 std::strcpy(out.runtime_version,status.runtime_version);std::strcpy(out.layout,status.layout);out.store_abi=status.store_abi;
 std::memcpy(out.active_store_sha256,status.active_store_sha256,sizeof(out.active_store_sha256));
 return WatchUpdate::Routes::valid(out);
}
bool sourceMatches(const risc_bank_status_v1& current) {
 if(!source_routed)return true;WatchUpdate::Routes::Source have{};
 return readSource(current,have)&&WatchUpdate::Routes::same(have,selected_source);
}
bool parseFirmwareCatalog() {
 source_routed=false;selected_source={};WatchUpdate::Slice value{json,json_size};
 WatchUpdate::Routes::Source have{};
 if(WatchUpdate::Routes::present(value,budget,nullptr)){
  risc_bank_status_v1 current={};current.struct_size=sizeof(current);
  if(!bank->status(bank->context,&current)||!readSource(current,have))return false;
 }
 return WatchUpdate::Routes::select(value,*catalog,have,selected_source,source_routed,budget,nullptr);
}
#endif
bool classifyCohort(WatchUpdate::Row& r,const risc_bank_status_v1& current) {
 r.view.availability=SOFTWARE_UPDATE_UNSUPPORTED;
#if UPDATE_SOURCE_ROUTES
 if(!sourceMatches(current)){std::strcpy(r.view.reason,"Installed source changed; check for updates again");return false;}
#endif
 if(!cohortSupported()){std::strcpy(r.view.reason,"Runtime has no paired cohort update support");return false;}
 const auto& target=catalog->cohort;
 if(!terminated(current.layout)||!terminated(current.runtime_version)||
    std::strcmp(r.layout,current.layout)||r.storeAbi!=current.store_abi||
    target.firmware_size>current.firmware_capacity||target.store_size!=current.store_capacity){
  std::strcpy(r.view.reason,"Unsupported bank layout, store ABI or capacity");return false;
 }
 risc_bank_cohort_status_v1 have={};have.struct_size=sizeof(have);
 if(bank->cohort_status(bank->context,&have)!=RISC_BANK_OK||
    !terminated(have.product)||!terminated(have.version)||!terminated(have.source_repo)||!terminated(have.source_revision)||
    std::strcmp(have.product,target.product)||std::strcmp(have.source_repo,target.source_repo)||
    !WatchUpdate::revision(have.source_revision)||!WatchUpdate::version(have.version)){
  std::strcpy(r.view.reason,"Installed product cohort identity unavailable or mismatched");return false;
 }
 std::strcpy(r.view.installed,have.version);
 if(!WatchUpdate::version(current.runtime_version)||t5_package_version_compare(target.runtime_version,current.runtime_version)<0){
  std::strcpy(r.view.reason,"Paired cohort would downgrade or cannot identify Runtime");return false;
 }
 int order=t5_package_version_compare(target.version,have.version);
 r.view.availability=order==1?SOFTWARE_UPDATE_AVAILABLE:SOFTWARE_UPDATE_CURRENT;
 std::strcpy(r.view.reason,order==1?"New product cohort; paired Runtime and boot store":"Current or older product cohort");
 return order==1;
}
bool classify() {
 risc_bank_status_v1 current={};current.struct_size=sizeof(current);
 if(!bank->status(bank->context,&current)||!current.store_abi)return false;
 if(!UPDATE_FIRMWARE&&!installedProductMatches())return false;
 if(UPDATE_FIRMWARE){
  for(uint32_t i=0;i<catalog->count;++i){auto& r=catalog->rows[i];
   if(r.pairedCohort){(void)classifyCohort(r,current);continue;}
   std::snprintf(r.view.installed,sizeof(r.view.installed),"%s",current.runtime_version);
   if(r.view.availability==SOFTWARE_UPDATE_USB_ONLY)continue;
   if(std::strcmp(r.layout,current.layout)||r.storeAbi!=current.store_abi||r.view.size>current.firmware_capacity){std::strcpy(r.view.reason,"Unsupported bank layout or store ABI");continue;}
   int order=t5_package_version_compare(r.view.version,current.runtime_version);
   if(order==2){std::strcpy(r.view.reason,"Installed Runtime version unavailable");continue;}
   r.view.availability=order==1?SOFTWARE_UPDATE_AVAILABLE:SOFTWARE_UPDATE_CURRENT;
   std::strcpy(r.view.reason,order==1?"New Runtime; keeps current apps and grants":"Current or older Runtime release");
  }return true;
 }
 char *installed=installed_manifest;
 bool ok=true;
 for(uint32_t i=0;i<current.app_count&&ok;++i){uint32_t n=0;int e=bank->get_app(bank->context,i,installed,RISC_BANK_MANIFEST_MAX,&n);
  if(e!=RISC_BANK_OK||!n||n>RISC_BANK_MANIFEST_MAX){ok=false;break;}
  WatchUpdate::WorkBudget b(budget,nullptr);WatchUpdate::Slice s{installed,n};char id[65]{};
  if(!WatchUpdate::str(s,"id",id,sizeof(id),b)){ok=false;break;}
  for(uint32_t j=0;j<catalog->count;++j){auto& r=catalog->rows[j];if(std::strcmp(r.native_id,id))continue;
   auto& have=catalog->scratch[0];auto& want=catalog->scratch[1];if(!WatchUpdate::manifest(s,id,have,b)||!WatchUpdate::manifest(r.manifest,id,want,b)){ok=false;break;}
   std::strcpy(r.view.installed,have.version);
   if(!WatchUpdate::authority(have,want)){std::strcpy(r.view.reason,"Changed requirements are not authorized");continue;}
   int order=t5_package_version_compare(r.view.version,have.version);
   r.view.availability=order==1?SOFTWARE_UPDATE_AVAILABLE:SOFTWARE_UPDATE_CURRENT;
   std::strcpy(r.view.reason,order==1?"Installed app update; native admission required":"Installed version is current or newer");
  }
 }
 std::memset(installed_manifest,0,sizeof(installed_manifest));return ok;
}
bool refresh(void*,uint64_t seconds) {
 if(!started||in_call||http_handle||bank_handle)return false;
 if(!WatchUpdate::CatalogUrl[0]){catalog->count=0;view={};view.struct_size=sizeof(view);view.state=SOFTWARE_UPDATE_LIST;return true;}
 if(seconds<1704067200ULL||seconds>4102444799ULL)return false;
 in_call=true;utc=seconds;json_size=0;catalog->count=0;view={};view.struct_size=sizeof(view);
 view.state=SOFTWARE_UPDATE_CATALOG;last_error=0;deadline=clock_api->monotonic_ms(clock_api->context)+300000;
 bool ok=open(WatchUpdate::CatalogUrl,WatchUpdate::CatalogMax);in_call=false;return ok;
}
bool status(void*,software_update_status_v1 *out) {
 if(!started||!out||out->struct_size<sizeof(*out))return false;
 view.count=catalog->count;view.resources_open=http_handle||bank_handle;*out=view;return true;
}
bool get(void*,uint32_t i,software_update_row_v1 *out) {
 if(!started||!out||out->struct_size<sizeof(*out)||i>=catalog->count)return false;*out=catalog->rows[i].view;return true;
}
bool begin(void*,uint32_t i,uint64_t seconds) {
 if(!started||in_call||http_handle||bank_handle||seconds<1704067200ULL||seconds>4102444799ULL||i>=catalog->count||catalog->rows[i].view.availability!=SOFTWARE_UPDATE_AVAILABLE)return false;
 in_call=true;utc=seconds;selected=i;auto& r=catalog->rows[i];risc_bank_status_v1 current={};current.struct_size=sizeof(current);
 if(!bank->status(bank->context,&current)||(!UPDATE_FIRMWARE&&!installedProductMatches())){in_call=false;return fail(RISC_BANK_UNAVAILABLE);}
 /* A catalog classification is not transaction authority. Re-read the live
  * layout/ABI/capacity before beginning; native admission still owns all bank
  * writes, image marker checks and the exact active-store digest. The v1 table
  * can serve both legacy ABI1 and the explicitly provisioned ABI2 layout. */
 if(!current.store_abi || (UPDATE_FIRMWARE && (r.pairedCohort?!classifyCohort(r,current):
    (std::strcmp(r.layout,current.layout)||r.storeAbi!=current.store_abi||r.view.size>current.firmware_capacity)))) {
  in_call=false;return fail(RISC_BANK_INVALID);
 }
 risc_bank_image_v1 image={};image.struct_size=sizeof(image);image.size=r.view.size;image.store_abi=current.store_abi;
 std::memcpy(image.sha256,r.digest,32);std::memcpy(image.active_store_sha256,current.active_store_sha256,32);
 int32_t e;
 if(UPDATE_FIRMWARE&&r.pairedCohort){
  auto& cohort=catalog->cohort;
  std::memcpy(cohort.active_store_sha256,current.active_store_sha256,sizeof(cohort.active_store_sha256));
  e=bank->begin_cohort(bank->context,&cohort,&bank_handle);
 }else e=UPDATE_FIRMWARE?bank->begin_firmware(bank->context,&image,&bank_handle):
  bank->begin_app(bank->context,r.native_id,r.manifest.data,(uint32_t)r.manifest.size,&image,&bank_handle);
 view.done=0;view.total=r.view.size;view.error=0;deadline=clock_api->monotonic_ms(clock_api->context)+300000;
 view.state=SOFTWARE_UPDATE_PREPARING;bool ok=e==RISC_BANK_OK;if(!ok)fail(e);in_call=false;return ok;
}
bool tick() {
 if(clock_api->monotonic_ms(clock_api->context)>=deadline)return fail(RISC_HTTP_TIMEOUT);
 if(view.state==SOFTWARE_UPDATE_CATALOG||view.state==SOFTWARE_UPDATE_DOWNLOAD){
  uint32_t n=0;int e=http->read(http->context,http_handle,chunk,sizeof(chunk),&n);
  if(n>sizeof(chunk))return fail(RISC_HTTP_SIZE);
  if(e==RISC_HTTP_AGAIN){if(n)return fail(RISC_HTTP_INVALID);return true;}
  if(e!=RISC_HTTP_OK&&e!=RISC_HTTP_EOF)return fail(e);
  if(n){if(view.state==SOFTWARE_UPDATE_CATALOG){if(n>WatchUpdate::CatalogMax-json_size)return fail(RISC_HTTP_SIZE);std::memcpy(json+json_size,chunk,n);json_size+=n;view.done=json_size;}
   else {if(n>view.total-view.done)return fail(RISC_HTTP_SIZE);int w=bank->write(bank->context,bank_handle,chunk,n);if(w!=RISC_BANK_OK)return fail(w);view.done+=n;}}
  if(e!=RISC_HTTP_EOF)return true;
  risc_http_response_v1 response={};response.struct_size=sizeof(response);
  if(http->info(http->context,http_handle,&response)!=RISC_HTTP_OK||response.status_code!=200)return fail(RISC_HTTP_STATUS);
  int closed=http->close(http->context,http_handle);if(closed!=RISC_HTTP_OK)return fail(closed);http_handle=0;
  if(view.state==SOFTWARE_UPDATE_CATALOG){
#if UPDATE_SOURCE_ROUTES
   if(!parseFirmwareCatalog()||!classify()){catalog->count=0;source_routed=false;selected_source={};return fail(RISC_HTTP_INVALID);}
#else
   if(!WatchUpdate::parse({json,json_size},UPDATE_FIRMWARE,*catalog,budget,nullptr)||!classify()){catalog->count=0;return fail(RISC_HTTP_INVALID);}
#endif
   view.state=SOFTWARE_UPDATE_LIST;view.done=view.total=0;return true;
  }
  if(view.done!=view.total)return fail(RISC_HTTP_SIZE);
  int finished=bank->finish(bank->context,bank_handle);if(finished!=RISC_BANK_OK)return fail(finished);
  view.state=SOFTWARE_UPDATE_VERIFYING;return true;
 }
 if(view.state==SOFTWARE_UPDATE_PREPARING||view.state==SOFTWARE_UPDATE_VERIFYING){
  risc_bank_status_v1 s={};s.struct_size=sizeof(s);int e=bank->step(bank->context,bank_handle,&s);if(e!=RISC_BANK_OK)return fail(e);
  if(s.state==RISC_BANK_FAILED)return fail(s.error);
  if(s.state==RISC_BANK_RECEIVING&&view.state==SOFTWARE_UPDATE_PREPARING){view.state=SOFTWARE_UPDATE_DOWNLOAD;return open(catalog->rows[selected].url,view.total);}
  if(s.state==RISC_BANK_READY&&view.state==SOFTWARE_UPDATE_VERIFYING){view.state=SOFTWARE_UPDATE_READY;return true;}
  return true;
 }return true;
}
bool step(void*) {
 if(!started||in_call)return false;
 if(view.state!=SOFTWARE_UPDATE_CATALOG&&view.state!=SOFTWARE_UPDATE_PREPARING&&view.state!=SOFTWARE_UPDATE_DOWNLOAD&&view.state!=SOFTWARE_UPDATE_VERIFYING)return true;
 in_call=true;bool ok=tick();in_call=false;return ok;
}
bool cancel(void*) {
 if(!started||in_call||(view.state==SOFTWARE_UPDATE_ACTIVATED||view.state==SOFTWARE_UPDATE_ACTIVATION_UNKNOWN))return false;in_call=true;
 bool ok=cleanup();view.state=ok?(catalog->count?SOFTWARE_UPDATE_LIST:SOFTWARE_UPDATE_IDLE):SOFTWARE_UPDATE_RETAINED;in_call=false;return ok;
}
bool activate(void*) {
 if(!started||in_call||view.state!=SOFTWARE_UPDATE_READY||http_handle||!bank_handle)return false;
 int e=bank->activate(bank->context,bank_handle);if(e!=RISC_BANK_OK){
  risc_bank_status_v1 s={};s.struct_size=sizeof(s);
  if(!bank->status(bank->context,&s)||s.state==RISC_BANK_ACTIVATION_UNKNOWN||s.state==RISC_BANK_ACTIVATED){view.state=SOFTWARE_UPDATE_ACTIVATION_UNKNOWN;view.error=e;return false;}
  return fail(e);
 }
 view.state=SOFTWARE_UPDATE_ACTIVATED;return true;
}
bool restart(void*) {return started&&!in_call&&(view.state==SOFTWARE_UPDATE_ACTIVATED||view.state==SOFTWARE_UPDATE_ACTIVATION_UNKNOWN)&&!http_handle&&bank->restart(bank->context,bank_handle);}
bool quiesce() {
 if(in_call||!cleanup())return false;catalog=nullptr;json=nullptr;started=false;http=nullptr;bank=nullptr;clock_api=nullptr;return true;
}
const void *dependency(const risc_provider_dependency_v1 *deps,size_t count,const char *name,size_t size) {
 const void *out=nullptr;for(size_t i=0;i<count;++i)if(deps[i].capability_id&&!std::strcmp(deps[i].capability_id,name)){
  if(out||deps[i].api_version!=1||!deps[i].api)return nullptr;const uint32_t *h=(const uint32_t*)deps[i].api;if(h[0]!=1||h[1]<size)return nullptr;out=deps[i].api;}return out;
}
bool start(const risc_provider_dependency_v1 *deps,size_t count) {
 if(started||in_call||http_handle||bank_handle||!deps||count!=3)return false;
 http=(const risc_http_client_v1*)dependency(deps,count,RISC_HTTP_CLIENT_CAPABILITY,sizeof(*http));
 bank=(const risc_bank_store_v1*)dependency(deps,count,RISC_BANK_STORE_CAPABILITY,RISC_BANK_STORE_V1_PREFIX_SIZE);
 clock_api=(const risc_platform_clock_api_v1*)dependency(deps,count,"platform.clock",sizeof(*clock_api));
 if(!http||!http->open||!http->read||!http->info||!http->close||!bank||!bank->status||!bank->get_app||!bank->begin_app||!bank->begin_firmware||!bank->step||!bank->write||!bank->finish||!bank->activate||!bank->abort||!bank->restart||!clock_api||!clock_api->monotonic_ms||!clock_api->sleep_ms)return false;
 catalog=&catalog_storage;json=json_storage;catalog->count=0;json_size=0;
 view={};view.struct_size=sizeof(view);started=true;return true;
}
void stop(){(void)quiesce();}
bool readiness(void*,software_update_readiness_v1 *out) {
 if(!started||!out||out->struct_size<sizeof(*out))return false;
 software_update_readiness_v1 result={};result.struct_size=sizeof(result);
 result.configured=WatchUpdate::CatalogUrl[0]!=0;
 result.network_required=result.configured;
 std::strcpy(result.reason,result.configured?"Update feed requires network access":"No update feed configured");
 *out=result;return true;
}
const software_update_metadata_api_v1 api={{1,sizeof(api),nullptr,refresh,step,status,get,begin,cancel,activate,restart},SOFTWARE_UPDATE_METADATA_TAG,SOFTWARE_UPDATE_METADATA_API_V1,readiness};
const risc_driver_v2 driver={2,sizeof(driver),UPDATE_FIRMWARE?"software-update-firmware":"software-update-apps",UPDATE_FIRMWARE?SOFTWARE_UPDATE_FIRMWARE_CAPABILITY:SOFTWARE_UPDATE_APPS_CAPABILITY,1,&api,start,stop,quiesce};
}
extern "C" __attribute__((visibility("default"))) const risc_driver_v2 *t5_driver_get(uint32_t abi){return abi==2?&driver:nullptr;}
