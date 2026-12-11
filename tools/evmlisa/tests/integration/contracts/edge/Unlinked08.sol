// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// edge case: call of a PUBLIC library function -> solc >= 0.5 leaves an unlinked placeholder
// (__$<34 hex>$__) in the runtime code; the wrapper replaces it by the zero address.
// The bank is also an exploitable reentrancy (unchecked update), so the analysis must still find it.
library MathLib08 {
    function add(uint a, uint b) public pure returns (uint) { return a + b; }
}
contract Unlinked08 {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] = MathLib08.add(balances[msg.sender], msg.value); }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        unchecked { balances[msg.sender] -= amount; }
    }
}
