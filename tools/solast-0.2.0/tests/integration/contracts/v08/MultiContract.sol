// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// several contracts in one file: an interface (no code), a clean helper and a vulnerable bank
interface IBank { function withdraw(uint amount) external; }
contract Helper {
    uint public x;
    function set(uint v) public { x = v; }
}
contract MultiContract is IBank {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) external {
        require(balances[msg.sender] >= amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        // unchecked: with 0.8's checked arithmetic a re-entrant over-withdrawal would revert,
        // the fixture would then not be exploitable (like the 0.4.26 version is)
        unchecked { balances[msg.sender] -= amount; }
    }
}
