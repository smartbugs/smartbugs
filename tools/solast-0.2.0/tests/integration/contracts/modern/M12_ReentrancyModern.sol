// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;
// positive: SWC-107 written with post-0.8.0 syntax (custom error, named mapping, transient, call options)
error InsufficientBalance(uint256 available, uint256 required);
contract ReentrancyModern {
    mapping(address user => uint256 balance) public balances;
    uint256 transient entered; // declared, deliberately not used as a guard
    function deposit() external payable { balances[msg.sender] += msg.value; }
    function withdraw(uint256 amount) external {
        uint256 b = balances[msg.sender];
        if (b < amount) revert InsufficientBalance(b, amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        unchecked { balances[msg.sender] -= amount; }
    }
}
