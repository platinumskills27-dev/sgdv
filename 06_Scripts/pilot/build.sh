set -e
P=$PWD/06_Scripts/pilot
cd 02_Tools/hesai
g++ -std=c++17 -O3 -pthread $(find libhesai -type d | sed 's/^/-I/') "$P/sdk.cpp" libhesai/Common/src/*.cc libhesai/Logger/src/logger.cc -o "$P/offline"
