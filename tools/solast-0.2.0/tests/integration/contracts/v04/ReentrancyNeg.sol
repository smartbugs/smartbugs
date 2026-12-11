pragma solidity 0.4.26;
// negative: checks-effects-interactions, the state is updated BEFORE the call
contract ReentrancyNeg {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        balances[msg.sender] -= amount;
        require(msg.sender.call.value(amount)());
    }
}
