// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// --main: SmartBugs looks for a contract named like the file (Bank); SolAST reads the whole file either way
contract Helper {
    function ping() public pure returns (uint) { return 1; }
}
contract Bank {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        unchecked { balances[msg.sender] -= amount; }
    }
}
