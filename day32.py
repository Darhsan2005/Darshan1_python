# print('secure connection has been eastablished to bank server')

# try:
#     p=int(input('enter your prinicipal amount:'))
#     t=int(input('enter the duration:'))
#     r=10
#     si=(p*t*r)/100
#     print('simple interest=',si)
# except:
#     print('please provide a numerical value')
# print('secure connection has been closed to the bank server')

print('execution started normaly')
lst=[10,20,30,40,50]
d={1:'c',2:'java',3:'python',4:'c++'}
try:
    r=int(int('enter the rank of language'))
    print(d[r])
    num=int(input('enter the index numerator'))
    den=int(input('enter the index denomenator'))
    print(lst[num]/lst[den])
except KeyError:
    print('key doesnt exit')
except IndexError:
    print('index out of the banks')
except ZeroDivisionError:
    print('division by zero')
except:
    print('they have some issue')
    print('execution terminatted normally')