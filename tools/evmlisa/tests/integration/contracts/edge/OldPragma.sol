pragma solidity ^0.4.2;
// edge case: open pragma; SmartBugs resolves ^0.4.2 to the newest 0.4.x (0.4.26)
contract OldPragma { uint public x; function f() public { x = 1; } }
