#include "bootstrap/Runtime.h"
#include "cohort_elf_admission.h"
#include <cassert>
int main(int argc,char**argv){
 assert(argc==3);std::ifstream input(argv[1],std::ios::binary);
 std::vector<uint8_t> bytes(std::istreambuf_iterator<char>(input),{});
 auto role=!strcmp(argv[2],"driver")?CohortElf::ElfRole::Driver:CohortElf::ElfRole::Application;
 assert(!bytes.empty()&&CohortElf::admitElf(bytes.data(),bytes.size(),role));
 CohortElf::missing="risc_runtime_get_api";assert(!CohortElf::admitElf(bytes.data(),bytes.size(),role));
 CohortElf::missing=nullptr;CohortElf::safe=false;assert(!CohortElf::admitElf(bytes.data(),bytes.size(),role));
 CohortElf::safe=true;bytes[0]=0;assert(!CohortElf::admitElf(bytes.data(),bytes.size(),role));
 puts("Actual selected Runtime ELF validator: admitted; missing import, unsafe state and corrupt header refused");
}
