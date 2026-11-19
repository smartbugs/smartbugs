pragma solidity 0.4.26;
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
        require(msg.sender.call.value(amount)());
        balances[msg.sender] -= amount;
    }
}
