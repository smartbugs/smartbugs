// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;
import "./Missing.sol";
// edge case: SolAST does not resolve imports and says nothing about a missing one
contract Importer { function f() external {} }
