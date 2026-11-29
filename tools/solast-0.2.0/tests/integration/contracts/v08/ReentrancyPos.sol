// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// positive: external call to msg.sender BEFORE the state update (SWC-107)
contract ReentrancyPos {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        // unchecked: with 0.8's checked arithmetic a re-entrant over-withdrawal would revert,
        // the fixture would then not be exploitable (like the 0.4.26 version is)
        unchecked { balances[msg.sender] -= amount; }
    }
}
