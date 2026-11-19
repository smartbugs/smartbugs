pragma solidity 0.4.26;
// edge case: like Unlinked04.sol, but the FILE NAME contains spaces: solc 0.4.x builds the library
// placeholder from the source path (__/sb/Unlinked Space.sol:<Library>__), which then contains spaces.
// The bank is also an exploitable reentrancy, so the analysis must still find it.
library MathLibSpace {
    function add(uint a, uint b) public pure returns (uint) { return a + b; }
}
contract UnlinkedSpace {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] = MathLibSpace.add(balances[msg.sender], msg.value); }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        require(msg.sender.call.value(amount)());
        balances[msg.sender] -= amount;
    }
}
