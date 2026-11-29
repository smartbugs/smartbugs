// SPDX-License-Identifier: MIT
pragma solidity 0.8.18;
// feature: named mapping parameters (0.8.18)
contract M05_NamedMapping {
    mapping(address user => uint256 balance) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
}
