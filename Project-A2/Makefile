CXX = g++
FLAGS = -O3 -std=c++17 -Wall -Wextra -march=native -fopenmp -ffp-contract=fast

all: bench-scalar bench-simd

bench-scalar: bench.cpp
	$(CXX) $(FLAGS) -DUSE_SIMD=0 -fno-tree-vectorize $< -o $@

bench-simd: bench.cpp
	$(CXX) $(FLAGS) -DUSE_SIMD=1 -fopt-info-vec-optimized=vectorization.txt $< -o $@


# Optional: reference BLAS for performance context (needs libopenblas-dev). Not part of 'all'.
bench-blas: bench_blas.cpp
	$(CXX) -O3 -std=c++17 -march=native $< -lopenblas -o $@
