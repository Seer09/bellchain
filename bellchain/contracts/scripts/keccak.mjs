import { keccak256 } from "ethers";
import { readFileSync } from "node:fs";
process.stdout.write(keccak256(readFileSync(process.argv[2])));
