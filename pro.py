# n1=int(input("Enter first number: "))
# n2=int(input("Enter second number: "))      
# operation=input("Enter operation:(+,-,*,/): ")
# if operation=="+":
#         print(n1+n2)
# elif operation=="-":
#         print(n1-n2)
# elif operation=="*":
#         print(n1*n2)
# elif operation=="/":
#         print(n1/n2)    
# else:
#         print("Invalid operation")
# num=int(input("Enter a number: "))
# for i in range(1,num+1):
#     if num%i==0:
#         print(i)
# num=int(input("Enter a number: "))
# fact=1
# for i in range(1,num+1):
#     fact=fact*i
# print("factorial of",fact)
# num=6 
# fact=1 
# for i in range (1,num+1): 
#     fact=fact*i 
# print("factorial of",fact)
# num=15 
# for i in range(1,num+1):
#  if num%i==0:
#   print(i)
# total=0
# for i in range(1,11):
#     total=total+i
# print("Sum of numbers from 1 to 10 is:", total)
# num=5
# for i in range(1,11):
#     print(i,"*",num,"=",i*num)
# count=0
# for i in range(1,20):
#     if i%2==0:
#         count=count+1
# print("Total even numbers between 1 and 20 is:",count)
# count = 0

# for i in range(1, 21):
#     if i % 2 != 0:
#         count = count + 1

# print("Odd numbers count:", count)
count=0 
for i in range(1,20): 
    if i%2==0: 
     count=count+i
print("count",count)