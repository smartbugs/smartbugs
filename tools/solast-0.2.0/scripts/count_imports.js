// Prints the number of import directives in a Solidity file: the "import" keyword tokens of the
// image's own @solidity-parser lexer. Comments are not tokens and a string literal is one token, so
// neither counts; a file with a syntax error is still tokenized. Tokenizing only (no AST) keeps the
// cost linear and small (0.8 s for a 634 KB file; a full parse took 38 s), so the count does not eat
// the deadline do_solidity.sh keeps for SmartBugs. On any failure prints 0: the notice is best effort.
// Usage: node count_imports.js <file>      (called by do_solidity.sh; SOLAST_CLI locates node_modules)
'use strict';
const fs = require('fs');
const { createRequire } = require('module');

let count = 0;
try {
  const parser = createRequire(process.env.SOLAST_CLI || '/app/dist/cli.js')('@solidity-parser/parser');
  const tokens = parser.tokenize(fs.readFileSync(process.argv[2], 'utf8'), { loc: false, range: false });
  count = tokens.filter((t) => t.type === 'Keyword' && t.value === 'import').length;
} catch (e) {
  count = 0;
}
process.stdout.write(String(count) + '\n');
