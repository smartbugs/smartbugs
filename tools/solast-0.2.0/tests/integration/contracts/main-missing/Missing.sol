// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// --main with no contract named like the file (Missing): SmartBugs reports that, SolAST reads the whole file
contract Helper {
    function ping() public pure returns (uint) { return 1; }
}
contract Other {
    mapping(address => uint) public balances;
    function deposit() public payable { balances[msg.sender] += msg.value; }
    function withdraw(uint amount) public {
        require(balances[msg.sender] >= amount);
        (bool ok, ) = msg.sender.call{value: amount}("");
        require(ok);
        unchecked { balances[msg.sender] -= amount; }
    }
}
