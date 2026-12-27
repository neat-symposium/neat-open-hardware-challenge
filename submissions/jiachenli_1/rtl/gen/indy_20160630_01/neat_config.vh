`define NEAT_NL 4         // integrators for each projected signal
`define NEAT_KS 32'h7543  // their leaks, 4 bits each: s = s - (s >>> K) + sum
`define NEAT_H 16         // hidden units
`define NEAT_ZB 15        // bits of a hidden sum
`define NEAT_YB 15        // bits of an output
