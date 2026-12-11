pragma solidity 0.4.26;
// positive: external call to msg.sender BEFORE the state update (SWC-107)
contract ReentrancyPos {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        require(msg.sender.call.value(amount)());
        balances[msg.sender] -= amount;
    }
}
