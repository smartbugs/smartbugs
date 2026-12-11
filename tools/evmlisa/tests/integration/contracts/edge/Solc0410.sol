pragma solidity 0.4.10;
// edge case: exact pragma 0.4.10 (SmartBugs fetches 0.4.0-0.4.9 from crytic/solc and 0.4.10+ from
// binaries.soliditylang.org)
contract Solc0410 { uint public x; function f() public { x = 1; } }
