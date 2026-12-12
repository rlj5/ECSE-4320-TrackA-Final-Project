CXX = g++
LINE_SIZE = 64
BASE = -std=c++20 -Wall -Wextra -pthread -DA4_LINE_SIZE=$(LINE_SIZE)

bench: bench.cpp hash_table.hpp
	$(CXX) $(BASE) -O3 -g -march=native bench.cpp -o $@

bench-tsan: bench.cpp hash_table.hpp
	$(CXX) $(BASE) -O1 -g -fsanitize=thread bench.cpp -o $@

bench-debug: bench.cpp hash_table.hpp
	$(CXX) $(BASE) -O1 -g bench.cpp -o $@

