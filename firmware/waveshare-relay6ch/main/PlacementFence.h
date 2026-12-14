#pragma once
#include <stdint.h>
#include <string.h>

namespace BiomeRelay {
// Stored in NVS once per placement advance. Stream epochs are independent and
// may change across reconnects without granting a new controller placement.
struct PlacementFence {
 char service[97]{}, epoch[129]{};
 uint64_t generation=0;

 bool assign(const char* s,const char* e,uint64_t g){
  if(!s||!*s||strlen(s)>=sizeof(service)||!e||!*e||strlen(e)>=sizeof(epoch)||!g)return false;
  strcpy(service,s);strcpy(epoch,e);generation=g;return true;
 }
 bool valid()const{
  return generation && service[0] && epoch[0] && memchr(service,0,sizeof(service)) && memchr(epoch,0,sizeof(epoch));
 }
 bool same(const PlacementFence& other)const{
  return valid() && other.valid() && !strcmp(service,other.service) && !strcmp(epoch,other.epoch) && generation==other.generation;
 }
 static bool epochNumber(const char* e,uint64_t& value){
  const char* p=strrchr(e,'-');p=p?p+1:e;
  if(!*p)return false;
  value=0;
  for(;*p;++p){
   if(*p<'0'||*p>'9'||value>(UINT64_MAX-uint64_t(*p-'0'))/10)return false;
   value=value*10+uint64_t(*p-'0');
  }
  return true;
 }
 bool advances(const PlacementFence& old)const{
  if(!valid())return false;
  if(!old.generation)return true;
  if(!old.valid()||strcmp(service,old.service))return false;
  if(!strcmp(epoch,old.epoch))return generation>old.generation;
  uint64_t previous=0,next=0;
  return epochNumber(old.epoch,previous)&&epochNumber(epoch,next)&&next>previous;
 }
 bool allows(unsigned mask,const PlacementFence* claim)const{
  // Legacy nonzero control is commissioned only before managed adoption.
  return !mask || (claim?same(*claim):!generation);
 }
};
}
