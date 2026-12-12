CXX = g++
FLAGS = -O3 -std=c++17 -Wall -Wextra -march=native

bench: bench.cpp filters.hpp
	$(CXX) $(FLAGS) bench.cpp -o $@

bench-sanitize: bench.cpp filters.hpp
	$(CXX) -O1 -g -std=c++17 -Wall -Wextra -fsanitize=address,undefined -fno-omit-frame-pointer bench.cpp -o $@

