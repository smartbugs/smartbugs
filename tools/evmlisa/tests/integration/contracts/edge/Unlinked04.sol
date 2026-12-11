pragma solidity 0.4.26;
// edge case: call of a PUBLIC library function -> solc leaves an unlinked placeholder
// (__<file>:<Library>___...) in the runtime code; the wrapper replaces it by the zero address.
// The bank is also an exploitable reentrancy, so the analysis must still find it.
library MathLib04 {
    function add(uint a, uint b) public pure returns (uint) { return a + b; }
}
contract Unlinked04 {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] = MathLib04.add(balances[msg.sender], msg.value); }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        require(msg.sender.call.value(amount)());
        balances[msg.sender] -= amount;
    }
}
