pragma solidity 0.4.26;
// control twin of Solc040.sol: identical source compiled with solc 0.4.26
// (tests whether a miss with 0.4.0 depends on the compiler version)
contract Solc040_0426 {
    mapping(address => uint) public balances;
    function deposit() payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) {
        if (balances[msg.sender] < amount) throw;
        if (!msg.sender.call.value(amount)()) throw;
        balances[msg.sender] -= amount;
    }
}
