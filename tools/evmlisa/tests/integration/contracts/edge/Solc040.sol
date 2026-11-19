pragma solidity 0.4.0;
// edge case: the oldest compiler SmartBugs supports (solc 0.4.0, from the crytic/solc repository).
// Exploitable reentrancy (deposit, then re-entrant withdraw). Control twin: Solc040_0426.sol
contract Solc040 {
    mapping(address => uint) public balances;
    function deposit() payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) {
        if (balances[msg.sender] < amount) throw;
        if (!msg.sender.call.value(amount)()) throw;
        balances[msg.sender] -= amount;
    }
}
