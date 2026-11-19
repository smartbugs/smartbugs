pragma solidity 0.4.26;
// edge case for --main: no contract is named like the file
contract SomethingElse { uint public x; function f() public { x = 1; } }
